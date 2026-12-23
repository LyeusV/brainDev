"""Find secrets (passwords, keys, tokens) before they land in notes.

  python .brain/hooks/preToolUse.py   Claude PreToolUse hook (Write|Edit|MultiEdit|NotebookEdit|Bash|PowerShell)
                                  into the brain that contain a secret; reads hook JSON from stdin, exit 2 = block
Shell commands: blocked only when the command text holds a secret and writes into the brain outside private/: a write
target (`> x`, `| tee x`, Set-Content/Out-File x, cp/mv destination, sed -i x, open(x, 'w'), Path(x).write_text,
node's writeFileSync('x')) inside the brain, `brain capture` / `brain task add|done`,
or a script write call (.write(, print(file=, open(.., 'w')) without a readable target, run in the brain or naming a
brain path outside private/. `2>&1`, `> /dev/null`, the clipboard and words in a commit message are no write. A guess
from the text: a script or `brain capture <file>` that reads the secret from elsewhere is missed, and so is a secret in
a commit message. Linked projects run this hook only for Write/Edit (Bash there is too frequent); Codex and Antigravity
have no such hook.
Also used by doctor (existing notes) and capture (text captures). Never prints the secret itself.
Found: known token formats and webhook links; passwords in links, command lines, login headers, cookies and Wi-Fi lines;
`name = value` / `name: value` (.env, config, JSON, YAML, XML) and Turkish or English sentences ("şifrem ...",
"the password is ..."). A password counts from 7 characters with letters and digits (or symbols), or as a number (PIN);
a value named secret, token, key ... from 10 characters that look random. Placeholders (<your-key>, sk-..., ${X},
changeme), references in code (os.environ[...], config.api_key) and paths do not count. The text is also read without its
Markdown marks (plain): **Password:** X, `X`, | Password | X | and a table's column named Password.
Known limits (a guess from the text, not a proof): a password made only of words (correcthorsebatterystaple) or
under 7 characters; a password with no word such as "password" or "şifre" next to it ("kedi1234 is the one");
seed phrases and short recovery codes; .pgpass lines; a secret split over two edits (an edit that adds only the value),
encoded, or in a picture or a PDF.
"""

import base64
import itertools
import json
import os
import posixpath
import re
import sys
from pathlib import Path

from core import fsUtil, paths
from safety import textClean

BRAIN = paths.ROOT
RAND = r"(?=[A-Za-z0-9_-]{0,200}\d)"  # a real key mixes in digits: "sk-learn-is-a-library" is no key
# Every pattern is linear: a name or prefix starts only where the character run starts (lookbehind on the whole run
# class, not just letters), lookaheads are bounded and nested repeats are capped. A lazy prefix that could restart
# after every - . _ made the scan quadratic (review 6 bug 11: 400 KB of "-" took minutes).
# The name of a group says how the value in it is judged: p password, k key, w word after "password" in a sentence,
# t the same after a short name (no number), b base64 of a Basic login, g a bare "token <value>", v only the placeholder check (none: the whole match).
START = r"(?<![A-Za-z0-9_.-])[A-Za-z0-9_.-]*?"  # the name may have a prefix: DB_PASSWORD, app.client_secret
PASS_NAME = r"(?:password|passwd|pwd|passphrase|passcode|(?:(?:şifre|sifre)(?!le(?:me|n|y|d|t))|parola)[a-zıi]{0,4}|psk|(?:wpa|wi-?fi|network)[_ -]?key|(?:wi-?fi|ağ)[ _-]anahtar[a-zıi]{0,4}|_pass)"
SHORT_NAME = r"(?<![A-Za-z])(?:pass|pw)"  # also "pass: 1523" of a test run: a number is no password here
MINE = r"(?:s|['’]?(?:[ıi]m(?:[ıi]z)?|[ıi]n(?:[ıi]z)?|[ıi]))?"  # keys, key'im, token'ımız
KEY_NAME = (r"(?:secret(?:[_-]?access)?(?:[_ -]?key)?|token" + MINE + r"|api[_ -]?key" + MINE + r"|access[_ -]?key|account[_-]?key|private[_-]?key|"
            r"preshared[_-]?key|app[_-]?key|auth[_-]?key|_pat(?![A-Za-z])|encryption[_-]?key|signing[_-]?key|credentials?|"
            r"(?:api|gizli|özel|erişim|şifreleme)[ _-]?anahtar[a-zıi]{0,6})")
ASSIGN = r"(?:[_-][A-Za-z0-9]+){0,4}[\"']?(?:\[\w{0,10}\]|\])?[ \t]{0,10}(?::=|=>|→|=(?!=)|:(?!:))[ \t]{0,10}"  # also os.environ["X"] = "...", char pass[] = "..."


def assigned(name: str, g: str) -> str:
    """name = "value" | 'value' | value, the value in group <g>q, <g>s or <g>."""
    return (r"(?i)" + START + name + ASSIGN + rf"(?:\"(?P<{g}q>[^\"\n]{{1,200}})\"|'(?P<{g}s>[^'\n]{{1,200}})'|"
            rf"(?P<{g}>[^\s\"'`<>;,]{{1,200}}))")


TOKEN = r"(?<![A-Za-z0-9_-])"
WORD = (r"(?<![\w.-])(?:passwords?|passcode|passphrase|pw|parola|şifre|sifre|(?:pin|puk)(?: code| kodu)?)"
        r"(?:['’]s(?=[ \t])|['’]?(?:m[ıi]z|n[ıi]z|l[ae]r[ıi]|s[ıi]|y[ıi]|m|n)?(?:[ıi]m|[ıi]|n[ıi])?)")
# "şifrem X", "sunucu parolası X", "the password for the NAS is X": no = or : needed after the word
SENTENCE = (r"(?i)" + WORD +
            r"(?:[ \t]{1,3}(?:for|of)(?:[ \t]{1,3}(?:the|my|our))?[ \t]{1,3}[\w.-]{1,30})?"
            r"(?P<sep>(?:[ \t]{0,3}:|(?:[ \t]{1,3}(?:is|are|was|şu|su|şudur|olarak|değişti|(?:changed|set|reset)[ \t]{1,3}to))+:?|"
            r"[ \t]{0,3}(?:->|→)|[ \t]{1,3}[-–—])?)"
            r"[ \t]{1,5}(?:[şb]u(?:dur)?[ \t]{0,3}:[ \t]{0,3})?[\"']?(?P<w>[^\s\"'`<>]{4,100})")
# "the password for the home router is X", "password of my NAS: X": more words between, so : or "is" must follow them
FAR = (r"(?i)" + WORD + r"[ \t]{1,3}(?:for|of|on|to|at|in)(?:[ \t]{1,3}[\"']?[\w.@&/()'’-]{1,40}[\"']?){1,6}?"
       r"(?P<sep>[ \t]{0,3}(?::|->|→)|[ \t]{1,3}(?:is|are|was)\b:?)[ \t]{1,5}[\"']?(?P<w>[^\s\"'`<>]{4,100})")
# "user / password: lye / X", "kullanıcı adı ve şifre: lye, X"
PAIR = (r"(?i)(?<![\w.-])(?:user(?:[ _-]?name)?|login|e-?mail|e-?posta|kullanıcı(?:[ _-]?adı)?|hesap)[ \t]{0,3}(?:[/&,+|-]|and|ve|ile)[ \t]{0,3}"
        + r"(?:" + WORD + r"|pass)[ \t]{0,3}(?P<sep>[:=]|->|→)[ \t]{0,3}[^\s/,|]{1,100}[ \t]{0,3}[/,|:+-][ \t]{0,3}(?P<w>[^\s\"'`<>]{4,100})")
# "## Wi-Fi şifresi" or "Şifre:", and the value alone on the next line
BELOW = (r"(?i)" + WORD + r"(?:[ \t]{0,3}\([^()\n]{1,40}\))?[*_`]{0,3}[ \t]{0,3}(?P<sep>:?)[*_`]{0,3}[ \t]{0,3}\n(?:[ \t]{0,8}\n){0,2}"
         r"(?:[ \t]{0,8}```\w{0,10}\n)?[ \t]{0,8}(?:[-*+>][ \t]{1,3})?[*_`\"']{0,3}(?P<w>[^\s\"'`<>|]{4,100})[*_`\"']{0,3}[ \t]{0,3}(?=\n|$)")
# "## API key" or "Token:", and the value alone on the next line
KEY_BELOW = (r"(?i)" + START + KEY_NAME + r"(?:[ \t]{0,3}\([^()\n]{1,40}\))?[*_`]{0,3}[ \t]{0,3}:?[*_`]{0,3}[ \t]{0,3}\n(?:[ \t]{0,8}\n){0,2}"
             r"(?:[ \t]{0,8}```\w{0,10}\n)?[ \t]{0,8}(?:[-*+>][ \t]{1,3})?[*_`\"']{0,3}(?P<k>[^\s\"'`<>|]{10,200})[*_`\"']{0,3}[ \t]{0,3}(?=\n|$)")
# WIFI_PASSWORD, STA_PSK ... as a name inside other text
NAMED_PASS = r"\w{0,40}?(?:password|passwd|passphrase|pass|pwd|psk|şifre|sifre|parola)\w{0,20}"
NAMED_KEY = r"\w{0,40}?(?:api_?key|token|secret|access_?key|auth_?key)\w{0,20}"
PATTERNS = [  # (kind, regex)
    ("private key", r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY(?: BLOCK)?-----(?P<v>[^-]{0,60})"),
    ("private key", r"\bPuTTY-User-Key-File-\d:|\bAGE-SECRET-KEY-1[A-Z0-9]{50,}"),
    ("AWS key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("GitLab token", r"\bglpat-[A-Za-z0-9_-]{20,}"),
    ("Anthropic key", TOKEN + r"sk-ant-" + RAND + r"[A-Za-z0-9_-]{20,}"),
    ("OpenAI key", TOKEN + r"sk-(?!ant-)" + RAND + r"[A-Za-z0-9_-]{20,}"),  # also sk-proj-, sk-svcacct-
    ("Stripe key", r"\b(?:[sr]k_(?:live|test)|whsec)_[A-Za-z0-9]{16,}"),
    ("Slack token", r"\b(?:xox[abposr]|xapp)-[A-Za-z0-9-]{10,}"),
    ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}"),
    ("Google token", TOKEN + r"(?:GOCSPX-[A-Za-z0-9_-]{20,}|ya29\.[A-Za-z0-9_-]{30,})"),
    ("Hugging Face token", r"\bhf_[A-Za-z0-9]{30,}"),
    ("npm token", r"\bnpm_[A-Za-z0-9]{36}"),
    ("service key", TOKEN + r"(?:SG\.[A-Za-z0-9_-]{16,60}\.[A-Za-z0-9_-]{30,}|SK[0-9a-f]{32}\b|key-[0-9a-f]{32}\b|"
                    r"dop_v1_[0-9a-f]{40,}|dapi[0-9a-f]{32}\b|shp(?:at|ss|ca|pa)_[0-9a-fA-F]{32}|ntn_[A-Za-z0-9]{30,}|"
                    r"secret_[A-Za-z0-9]{40,}|lin_api_[A-Za-z0-9]{30,}|HRKU-[A-Za-z0-9_-]{30,}|"
                    r"pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{30,}|"
                    r"[MNO][A-Za-z0-9_-]{23,25}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,}|"  # Discord bot
                    r"(?:gsk_|xai-|pplx-|r8_)[A-Za-z0-9]{30,}|tskey-[a-z]{3,10}-[A-Za-z0-9-]{12,}|tvly-[A-Za-z0-9-]{20,}|sbp_[0-9a-f]{40})"),
    ("recovery key", r"(?<![\d-])(?P<v>\d{6}(?:-\d{6}){7})(?![\d-])"),  # BitLocker
    ("recovery key", r"(?i:\b(?:2fa|mfa|totp|otp|authenticator|iki (?:adımlı|faktörlü)))\b[^\n]{0,40}?[ \t:=]"
                     r"(?P<v>(?=[A-Z2-7]{0,63}[2-7])[A-Z2-7]{16,64}|(?=[a-z2-7 ]{0,60}[2-7])(?:[a-z2-7]{4} ){3,12}[a-z2-7]{4})(?![\w-])"),
    ("Telegram bot token", r"(?<![A-Za-z0-9_])(?:bot)?\d{8,10}:" + RAND + r"[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])"),
    ("webhook URL", r"\bhooks\.slack\.com/services/T[A-Z0-9]{6,20}/B[A-Z0-9]{6,20}/[A-Za-z0-9]{16,}|"
                    r"\bdiscord(?:app)?\.com/api/webhooks/\d{10,25}/[A-Za-z0-9_-]{30,}|"
                    r"\.webhook\.office\.com/webhookb2/[A-Za-z0-9@-]{10,100}/IncomingWebhook/[A-Za-z0-9]{20,}|"
                    r"\boutlook\.office\.com/webhook/[A-Za-z0-9@-]{10,100}/IncomingWebhook/[A-Za-z0-9]{20,}|"
                    r"\bhooks\.zapier\.com/hooks/catch/\d{3,12}/[A-Za-z0-9]{5,}"),
    ("signed URL", r"[?&]sig=(?P<v>[A-Za-z0-9%+/=]{30,})"),
    ("JWT", TOKEN + r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    ("bearer token", r"(?i)\bbearer[ \t]{1,10}(?P<v>(?=[A-Za-z0-9._~+/-]{0,200}\d)[A-Za-z0-9._~+/-]{20,}=*)"),
    ("login header", r"(?i)\bbasic[ \t]{1,5}(?P<b>[A-Za-z0-9+/]{8,200}={0,2})"),
    ("login header", r"(?i)\bauthorization[\"']?[ \t]{0,3}[:=][ \t]{0,3}[\"']?(?:token|apikey|api-key|key|bot)[ \t]{1,5}"
                     r"(?P<v>(?=[A-Za-z0-9._~+/=-]{0,200}\d)[A-Za-z0-9._~+/=-]{20,})"),
    ("session cookie", r"(?i)(?<![A-Za-z0-9_-])(?:PHPSESSID|JSESSIONID|connect\.sid|sessionid|session)="
                       r"(?P<k>[A-Za-z0-9%._+/-]{16,200})"),
    ("password in URL", r"(?<![A-Za-z0-9+.-])[a-z][a-z0-9+.-]{0,30}://(?P<user>[^\s:/@]{0,200}):(?!(?P=user)@)(?P<v>[^\s/@]{3,200})@[^\s/]"),
    ("password in command", r"\bcurl\b[^\n]{0,300}?[ \t](?:-u|--user)(?:[ \t]{1,3}|=)[\"']?[^\s:\"'$]{1,100}:"
                            r"(?P<p>[^\s\"'$]{6,200})"),
    ("password in command", r"\b(?:sshpass|docker[ \t]+login)\b[^\n]{0,200}?[ \t]-p[ \t]{0,3}[\"']?(?P<p>[^\s\"'$]{6,200})"),
    ("password in command", r"\bmysql(?:dump|admin)?\b[^\n]{0,200}?[ \t]-p(?P<p>[^\s\"'$-][^\s\"'$]{5,200})"),
    ("password in command", r"(?i)\bnet[ \t]+use\b[^\n]{0,200}?/user:[^\s]{1,100}[ \t]+(?P<p>[^\s/*][^\s]{5,200})"),
    ("password in command", r"--(?:password|passwd|pass)(?:[ \t]{1,3}|=)[\"']?(?P<p>[^\s\"'$<-][^\s\"']{5,200})"),
    ("password in command", r"--(?:token|api-key|secret)(?:[ \t]{1,3}|=)[\"']?(?P<k>[^\s\"'$<-][^\s\"']{9,200})"),
    ("Wi-Fi password", r"\bWIFI:[^\n]{0,200}?;P:(?P<p>[^;\n]{6,200});|(?i:key content|anahtar (?:İ|i)çeriği)[ \t]{1,20}:"
                       r"[ \t]{1,5}(?P<v>\S{8,100})"),
    ("password or key", assigned(PASS_NAME, "p")),
    ("password or key", assigned(SHORT_NAME, "t")),
    ("password or key", assigned(KEY_NAME, "k")),
    ("password or key", r"(?i)<(?:password|passwd|pwd)>(?P<p>[^<\n]{6,200})</|"
                        r"<(?:secret|token|api[_-]?key)>(?P<k>[^<\n]{10,200})</|"
                        r"\bkey=[\"'][A-Za-z]{0,30}(?:password|secret|token|apikey)[\"'][ \t]{1,5}value=[\"'](?P<kq>[^\"'\n]{10,200})"),
    ("password or key", r"(?i)#[ \t]{0,3}define[ \t]{1,10}" + NAMED_PASS + r"[ \t]{1,20}\"(?P<pq>[^\"\n]{1,200})\"|"
                        r"\bdefine\([ \t]{0,3}[\"']" + NAMED_PASS + r"[\"'][ \t]{0,3},[ \t]{0,3}[\"'](?P<ps>[^\"'\n]{1,200})[\"']"),
    ("password or key", r"(?i)#[ \t]{0,3}define[ \t]{1,10}" + NAMED_KEY + r"[ \t]{1,20}\"(?P<kq>[^\"\n]{1,200})\"|"
                        r"\bdefine\([ \t]{0,3}[\"']" + NAMED_KEY + r"[\"'][ \t]{0,3},[ \t]{0,3}[\"'](?P<ks>[^\"'\n]{1,200})[\"']"),
    ("Wi-Fi password", r"(?i)\bwifi\w{0,10}\.(?:begin|softAP|addAP)\([^,\n]{1,100},[ \t]{0,5}\"(?P<pq>[^\"\n]{1,200})\""),
    ("password or key", SENTENCE),
    ("password or key", FAR),
    ("password or key", PAIR),
    ("password or key", BELOW),
    ("password or key", KEY_BELOW),
    ("password or key", r"(?i)\b(?:set|chang|reset|updat)(?:e|ed|ing|ting)?[ \t]{1,3}(?:[\w'-]{1,20}[ \t]{1,3}){0,3}?pass(?:word|code|phrase)"
                        r"(?P<sep>[ \t]{1,3}to)[ \t]{1,3}[\"']?(?P<w>[^\s\"'`<>]{4,100})"),
    ("password or key", r"(?i)(?<![\w.-])(?:pin|puk)(?:['’]?(?:i|im|imiz|iniz|in))?(?: code| kodu)?[ \t]{0,3}(?P<sep>[:=])[ \t]{0,3}"
                        r"(?P<w>[#*]?\d{4,12}[#*]?)(?![\w.-])"),  # PIN:4821, PIN = 4821
    ("password or key", r"(?i)(?<![\w.-])(?:token|api[ _-]?key|secret|(?:api|gizli|özel|erişim)[ _-]?anahtar)"  # token'ımız X, the API key is X
                        r"(?:['’]?[ıi][mn](?:[ıi]z)?[ \t]{1,5}(?=[^\s\"'`<>]{10})|[ \t]{1,3}(?:is|şu)[ \t]{1,5}(?=[^\s\"'`<>]{16}))(?P<k>[A-Za-z0-9_-]{10,200})(?![\w.(/-])"),
    ("password or key", r"(?i)(?<![\w.-])(?:token|api[ _-]?key|secret)(?:[ \t]{1,3}(?:is|şu))?:?[ \t]{1,5}"
                        r"(?P<g>(?=[A-Za-z0-9_-]{0,100}\d)[A-Za-z0-9_-]{24,100})"),  # g: only when nothing else said it
]
COMPILED = [(name, re.compile(p)) for name, p in PATTERNS]
CHUNK, OVERLAP = 4000, 400  # scan(): piece size and overlap
# docs and examples: sk-..., <your-key>, xxxx, AKIAIOSFODNN7EXAMPLE, YOUR_TOKEN, ${TOKEN}, changeme, ****
PLACEHOLDER = re.compile(r"(?i)\.\.\.|…|[<>{}]|\$\(|x{4,}|\*{3,}|0{6,}|example|sample|your[_-]|placeholder|"
                         r"dummy|fake|redacted|changeme|change[_-]me|replace[_-]?me|insert[_-]|not[_-]?a[_-]?real|"
                         r"^(?:pass(?:word)?|secret|pwd|token|test|demo)\d?$")
# words that look like a password next to "password" and are none: tools and methods, dates, versions
NOT_PASSWORD = re.compile(r"(?i)^(?:(?:1|one|last)password|keepass(?:xc)?\d*|(?:sha|md|aes|rsa|ed|argon|bcrypt|scrypt|"
                          r"pbkdf|utf|base|oauth|x|h|ipv)[-_]?\d{1,5}[a-z]{0,3}(?:-(?:gcm|cbc|ctr|ccm|xts|siv|rsa|ecdsa|poly1305|sha\d{1,3})){0,3}|[2m]fa|"
                          r"\d{4}-\d{2}-\d{2}(?:.{0,8}|[T ][\d:.]{4,15}(?:Z|[+-][\d:]{2,5})?)|(?:required|nullable|sometimes|string|confirmed)[|:].{0,150}|v?\d{1,4}(?:\.\d{1,4})+|\d{1,4}-\d{1,4}|\d{2,5}x\d{2,5}|"
                          r"(?:at-least|min|max|minimum|maximum)[a-z]{0,6}[-_=:]?\d.{0,20}|(?:bytes|u?int|float|n?varchar|char)\d{1,4}|[*&@][A-Za-z_.-]+)$")  # the last: a YAML alias, @property
CALL = re.compile(r"^[\w.$:]{1,100}\(|^[A-Za-z_][\w.]{0,100}\[[\w.:\[\]\"'-]{0,100}(?:$|\][*+/-])|\[[\"'$]?\w{0,100}[\"']?\]?$")  # getToken(x), os.environ[, row["pw"], tokens[1:-1]
# unquoted and built like a name in code: args.password1, user_password, userPassword2
NAME_IN_CODE = re.compile(r"^(?:[A-Za-z_]\w{0,60}(?:\??\.[A-Za-z_]\w{0,60}){1,8}\??|[a-z]{1,30}(?:_[a-z]{1,30}\d?){1,8}|"
                          r"[A-Z]{1,30}(?:_[A-Z0-9]{1,30}){1,8}|[a-z]{2,30}(?:[A-Z][a-z]{1,30}){1,8}\d?)$")
OWN_NAME = re.compile(r"(?i)pass|pwd|secret|token|hash|şifre|sifre")  # a name in code after "password:" (hashedPassword2)
FIELD = re.compile(r"^[a-z]{1,30}(?:_[a-z]{1,30}\d?){1,8}$")  # birth_date2 on the line after "password": a list of fields
COUNTED = re.compile(r"[ \t]{1,3}(?:adet|tane|pcs|pieces)\b", re.I)  # PIN: 12345 adet
UUID = re.compile(r"(?i)^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}
TARGET = r"(\"[^\"\n]{1,400}\"|'[^'\n]{1,400}'|[^\s;|&<>()\"']{1,400})"  # one path argument
WRITE_TARGETS = [re.compile(p, re.I) for p in (  # shell forms whose argument is the file written
    r"(?<![-=<>&0-9])[0-9&]?>>?(?![&=>])\|?[ \t]{0,10}" + TARGET,  # > x, >> x, 2> x, &> x, >| x; not 2>&1, >=, ->
    r"(?:^|[;&|\n({])[ \t]{0,10}tee\b(?:[ \t]{1,10}-{1,2}[A-Za-z-]{1,20})*[ \t]{1,10}" + TARGET,
    r"::(?:WriteAll|AppendAll)(?:Text|Lines|Bytes)\([ \t]{0,10}" + TARGET,  # PowerShell: [IO.File]::WriteAllText(x, ...)
    r"\bopen\([ \t]{0,10}" + TARGET + r"[ \t]{0,10},[ \t]{0,10}(?:mode[ \t]{0,3}=[ \t]{0,3})?[\"'][wax]",
    r"\bPath\([ \t]{0,10}" + TARGET + r"[ \t]{0,10}\)[ \t]{0,10}\.[ \t]{0,10}write_(?:text|bytes)\b",
    r"\b(?:(?:writeFile|appendFile)(?:Sync)?|createWriteStream)\([ \t]{0,10}(\"[^\"\n]{1,400}\"|'[^'\n]{1,400}')",  # node
)]
# PowerShell's writers (ac, sc: Add-Content, Set-Content in Windows PowerShell) and their arguments
CMDLET = re.compile(r"(?:\b(?:Set-Content|Add-Content|Out-File|Tee-Object|New-Item)\b|(?:^|[;&|\n({])[ \t]{0,10}(?:ac|sc|ni)(?=[ \t]))"
                    r"((?:\"[^\"\n]{0,2000}\"|'[^'\n]{0,2000}'|[^;&|\n\"'>]){0,2000})", re.I)
SWITCHES = ("-force", "-append", "-nonewline", "-noclobber", "-passthru", "-confirm", "-whatif", "-asbytestream", "-verbose")
# sed/perl and their arguments up to the next ; & | > outside quotes
IN_PLACE = re.compile(r"(?:^|[;&|\n(]|\bxargs)[ \t]{0,10}(?:sed|perl)\b((?:\"[^\"\n]{0,2000}\"|'[^'\n]{0,2000}'|"
                      r"[^;&|\n\"'>]){0,2000})")
# brain's own commands that write their argument into the brain
BRAIN_WRITE = re.compile(r"(?:^|[;&|\n(])[ \t]{0,10}(?:env[ \t]{1,5})?(?:[A-Za-z_]\w{0,40}=[^\s;|&]{0,200}[ \t]{1,5}){0,5}"
                         r"(?:(?:python3?|py)(?:[ \t]{1,5}-[A-Za-z0-9.]{1,10}){0,5}[ \t]{1,5}"
                         r"[\"']?[^\s\"';|&]{0,300}brain\.py|[\"']?[^\s\"';|&]{0,300}(?<![\w-])brain(?:\.cmd|\.exe)?)[\"']?[ \t]{1,5}"
                         r"(?:capture|task[ \t]{1,5}(?:add|done))\b([^;&|\n]{0,4000})")
CHDIR = re.compile(r"(?:^|[;&|\n({])[ \t]{0,10}(?:cd|pushd|chdir|sl|Set-Location)[ \t]{1,10}(?:(?:/d|-(?:Literal)?Path)[ \t]{1,10})?" + TARGET, re.I)
COPY = re.compile(r"(?:^|[;&|\n(]|\bxargs)[ \t]{0,10}(?:cp|mv|copy|move|Copy-Item|Move-Item)\b([^;&|\n]{0,2000})", re.I)
ARG = re.compile(r"\"[^\"\n]*\"|'[^'\n]*'|\S+")
NULL_TARGETS = {"/dev/null", "$null", "nul", "null", "/dev/stdout", "/dev/stderr"}
CODE_WRITE = re.compile(r"\.write\(|\bwrite_(?:text|bytes)\(|\bwritelines\(|\bprint\([^)\n]{0,2000}\bfile[ \t]{0,3}=|"
                        r"\bopen\([^)\n]{0,2000},[ \t]{0,10}(?:mode[ \t]{0,3}=[ \t]{0,3})?[\"'][wax]|"
                        r"\b(?:(?:writeFile|appendFile)(?:Sync)?|createWriteStream)\(|"
                        r"\b(?:Set-Content|Add-Content|Out-File|New-Item|WriteAllText)\b", re.I)



def placeholder(value: str, kind: str = "") -> bool:
    """A value made for docs or examples, not a real secret."""
    if kind == "private key":  # value: the text after the header; a bare header counts (doctor, half pasted keys)
        return bool(re.search(r"\.\.\.|…|[<{]", value))
    core = re.sub(r"^[A-Za-z]+[_-]", "", value)  # drop a prefix such as ghp_ or sk- before counting characters
    return bool(PLACEHOLDER.search(value)) or len(set(core.lower()) - set("-_")) <= 3


def reference(value: str) -> bool:
    """A path, a link (also to the note in private/ that holds it) or a variable instead of the value itself."""
    return "://" in value or bool(re.match(r"^(?:[A-Za-z]:[\\/]|[\\/~.$%]|!(?:vault|secret|env_var|GetAtt|Ref|Sub|ImportValue)$|!?\[\[|(?:[\w.-]{1,60}[\\/]){0,8}private(?:[\\/]|-\d{4}-\d\d-\d\d))", value))


def isPassword(value: str, sep: bool = True) -> bool:
    """Something a person would use as a password: 7+ characters with letters and digits or symbols, or a number
    (4+ digits after : or "is", 6+ without)."""
    if reference(value) or NOT_PASSWORD.match(value) or placeholder(value):
        return False
    if re.fullmatch(r"[#*]?\d{4,12}[#*]?", value):
        return sep or len(value) >= 6
    return (len(value) >= 7 and any(c.isalpha() for c in value)
            and any(c.isdigit() or c in "!@#$%^&*+=?" for c in value.rstrip("!?.")))


def isKey(value: str) -> bool:
    """A value of a secret-ish name that looks random: 10+ characters, letters and digits, no words joined by - _ .
    (v2-release-notes, gpt4o-mini)."""
    if len(value) < 10 or " " in value or reference(value) or NOT_PASSWORD.match(value) or placeholder(value):
        return False
    if not (any(c.isdigit() for c in value) and any(c.isalpha() for c in value)):
        return False
    parts = [p for p in re.split(r"[-_.]", value) if p]
    return not (len(parts) > 1 and all(p.isalpha() or len(p) <= 5 for p in parts))


def isPin(value: str, sep: bool) -> bool:
    """A number, or a mix of small and capital letters, digits and symbols. Anything else after "pin" is a pin of a chip:
    SPI1_SCK, GPIO21/GPIO22, PA15/JTDI, RELAY_1, TRIG=D7."""
    if number := re.match(r"([#*]?\d{4,12}[#*]?)(?:/|$)", value):
        return isPassword(number[1], sep)
    return isPassword(value, sep) and all(re.search(x, value) for x in ("[a-zçğıöşü]", "[A-ZÇĞİÖŞÜ]", r"\d", r"[!@#$%^*?]"))


def secretMatch(m: re.Match, kind: str) -> bool:
    """The match holds a real secret: judged by the name of the group that took the value (see PATTERNS)."""
    group = next((n for n, v in m.groupdict().items() if v is not None and n not in ("sep", "user")), None)
    value = m.group(group) if group else m.group(0)
    if group is None or group == "v":
        return not placeholder(value, kind)
    if group == "b":
        try:
            user, colon, password = base64.b64decode(value + "=" * (-len(value) % 4)).decode("utf-8").partition(":")
        except ValueError:
            return False
        return bool(colon and len(password) >= 4 and password.isprintable() and not placeholder(password))
    quoted = group[1:] in ("q", "s")
    value = value.rstrip(".,;:)]}")
    if not quoted and (CALL.search(value) or NAME_IN_CODE.match(value) and (group != "w" or OWN_NAME.search(value))):
        return False
    if group[0] == "w":  # "kart pini 4821", "şifresi 4821": a number may follow at once, a year not
        own = re.search(r"(?i)(?:[ıi]|m|kodu|code)$", m.group(0)[:m.start("w") - m.start()].rstrip(" \t\"'")) and not re.match(r"(?:19|20)\d\d$", value)
        below = "\n" in m.group(0)
        if below and FIELD.match(value):
            return False
        judge = isPin if m.group(0)[:3].lower() in ("pin", "puk") else isPassword
        if judge is isPin and COUNTED.match(m.string, m.end("w")):
            return False
        return judge(value, bool(m.group("sep") or own or below))
    if group[0] in "pt":
        return " " not in value and isPassword(value) and not (group[0] == "t" and value.isdigit())
    if kind == "session cookie" and UUID.match(value):
        return False  # a session id in a log or note, not a login
    return isKey(value)


def chunks(text: str):
    """The text in overlapping pieces of CHUNK characters: a safety net that keeps any one regex run short even on a
    5 MB capture; OVERLAP is longer than any secret, so one cut in half is still whole in the next piece."""
    if len(text) <= CHUNK:
        yield text
        return
    for i in range(0, len(text), CHUNK - OVERLAP):
        yield text[i:i + CHUNK]
        if i + CHUNK >= len(text):
            return


NAMED = re.compile(r"(?i)pass|pwd|\bpw\b|şifre|sifre|parola|\bpin|\bpuk|token|secret|key|anahtar")
MARKS = re.compile(r"(?<![A-Za-z0-9*_`])[*_`]{1,3}(?=[^\s*_`])|(?<=[^\s*_`])[*_`]{1,3}(?![A-Za-z0-9*_`])")  # **x**, `x`, _x_
NOTE = re.compile(r"[ \t]{1,3}\([^()\n]{1,40}\)(?=[ \t]{0,3}[:=])")  # Password (NAS): x


def plain(text: str) -> str:
    """The lines that name a secret, without Markdown marks; a table row as `a: b: c`, its cells also as `<column>: <cell>`."""
    out, columns, last = [], [], []
    for line in text.split("\n"):
        cells = []
        if "|" in line:
            cells = [MARKS.sub("", c.strip()) for c in line.strip().strip("|").split("|")][:50]
            if "-" in line and not line.strip(" \t|:-"):  # |---|:--|
                columns, cells = [c if NAMED.search(c) else "" for c in last], []
            out += [f"{c}: {x}" for c, x in zip(columns, cells) if c]
        else:
            columns = []
        last = cells
        if NAMED.search(line):
            out.append(NOTE.sub("", ": ".join(cells) if len(cells) > 1 else MARKS.sub("", line)))
    return "\n".join(out)


def scan(text: str) -> list[str]:
    """Kinds of secrets found (no values); example and placeholder values are skipped. Invisible characters are
    removed first: `ghp_\u200b...` must not hide a token (2026-12-17 report)."""
    text = textClean.clean(text)
    simple, found = plain(text), []
    for name, rx in COMPILED:
        if "g" in rx.groupindex and found:
            continue
        for view in (text, simple) if name == "password or key" else (text,):
            if name not in found and any(secretMatch(m, name) for piece in chunks(view) for m in rx.finditer(piece)):
                found.append(name)
    return found


def written(toolInput: dict) -> str:
    parts = [toolInput.get(key, "") for key in ("content", "new_string", "new_source")]
    edits = toolInput.get("edits")
    parts += [e.get("new_string", "") for e in (edits if isinstance(edits, list) else []) if isinstance(e, dict)]
    return "\n".join(p for p in parts if isinstance(p, str))


def unquote(arg: str) -> str:
    return arg[1:-1] if len(arg) > 1 and arg[0] == arg[-1] and arg[0] in "\"'" else arg


def normPath(text: str) -> str:
    """Lower case, forward slashes, Git Bash /c/x as c:/x."""
    text = text.replace("\\", "/").lower()
    return re.sub(r"^/([a-z])/", r"\1:/", text)


def cmdletTarget(args: list[str]) -> str:
    """The file a PowerShell cmdlet writes: -Path (or -FilePath, -LiteralPath), else the first argument without a name;
    New-Item's -Name comes behind it."""
    named, first, name = {}, "", ""
    for arg in args:
        if re.match(r"-[A-Za-z]", arg):
            name, _, value = arg.lower().partition(":")
            if value:
                named[name] = arg.partition(":")[2]
            name = "" if value or any(s.startswith(name) for s in SWITCHES) else name
        elif name:
            named[name], name = arg, ""
        else:
            first = first or arg
    path = next((v for n, v in named.items() if len(n) > 2 and any(p.startswith(n) for p in ("-path", "-filepath", "-literalpath", "-pspath"))), first)
    if any(n.startswith(("-it", "-ty")) and unquote(v).lower().startswith("d") for n, v in named.items()):
        return ""  # a folder holds no text
    inside = unquote(named.get("-name", ""))
    return f"{unquote(path) or '.'}/{inside}" if inside else unquote(path)


def writeTargets(command: str) -> list[tuple[int, str]]:
    """Paths the command writes to, as far as the text shows, with the place in the text: redirects (not 2>&1 or /dev/null),
    tee, Set-Content, Add-Content, Out-File, cp/mv/Copy-Item/Move-Item destination, open(path, 'w'), Path(path).write_text."""
    targets = [(m.start(1), unquote(m.group(1))) for rx in WRITE_TARGETS for m in rx.finditer(command)]
    for m in IN_PLACE.finditer(command):
        args = ARG.findall(m.group(1))
        if not any(re.match(r"-[A-Za-z]{0,5}i|--in-place", a) for a in args):
            continue
        scripted = any(re.match(r"-[A-Za-z]{0,5}[ef]$|--expression|--file", a) for a in args)
        rest = [a for i, a in enumerate(args) if not a.startswith("-")
                and not (i and re.match(r"-[A-Za-z]{0,5}[eEf]$|--expression$|--file$", args[i - 1]))]
        targets += [(m.start(), unquote(a)) for a in (rest if scripted else rest[1:])]  # without -e the first one is the script
    for m in CMDLET.finditer(command):
        if to := cmdletTarget(ARG.findall(m.group(1))):
            targets.append((m.start(1), to))
    for m in COPY.finditer(command):
        args = [unquote(a) for a in ARG.findall(m.group(1)) if not a.startswith("-")]
        if len(args) >= 2:
            targets.append((m.start(), args[-1]))
    return [(at, t) for at, t in targets if t and t.lower() not in NULL_TARGETS]


def inBrain(path: str, base: Path | None, brain: Path) -> bool | None:
    """True: the path is in the brain and not in private/; False: elsewhere or in private/; None: cannot tell (a
    relative path without a usable cwd, a $variable)."""
    norm, root = normPath(path), normPath(brain.as_posix()).rstrip("/")
    if re.match(r"^(?:[a-z]:)?/", norm):  # private/../inbox is inbox, a link into the brain is the brain
        norm = posixpath.normpath(norm)
        real = os.path.realpath(norm if os.name == "nt" else path)
        if norm != root and not norm.startswith(root + "/") or os.path.exists(os.path.dirname(real)):
            norm = normPath(Path(real).as_posix())
    if norm == root or norm.startswith(root + "/"):
        rel = norm[len(root):].strip("/").split("/")
        return "private" not in [x.lower() for x in (rel if rel[-1:] == ["private"] else rel[:-1])]
    if re.match(r"^(?:[a-z]:/|/|~)", norm):
        return False  # another absolute path
    if "$" in norm or "%" in norm:
        return None
    if base is None:
        return False  # a relative path outside the brain's folder
    try:
        full = (base / path).resolve()
    except (OSError, ValueError):
        return None
    if full != brain and brain not in full.parents:
        return False
    return not fsUtil.isPrivate((full if full.name.lower() != "private" else full / "x").relative_to(brain).as_posix())


def closes(text: str, start: int) -> int:
    """Where a bracket that was opened before start is closed: `(cd x && ls); ...` is back where it was. Else the end."""
    depth = 0
    for m in re.finditer(r"[()]", text[start:start + 20_000]):
        depth += 1 if m.group() == "(" else -1
        if depth < 0:
            return start + m.start()
    return len(text)


def walked(now: Path | None, moves: tuple[str, ...]) -> Path | None:
    for to in moves:
        if re.search(r"[$%]|^-$", to):
            continue
        to = os.path.expanduser(re.sub(r"^/([A-Za-z])(?=/|$)", r"\1:/", to) if os.name == "nt" else to)
        if now or os.path.isabs(to):
            now = Path(os.path.normpath((now or Path()) / to))
    return now


def writesIntoBrain(command: str, cwd, brain: Path) -> bool:
    """The command writes into the brain outside private/ (see the module doc). Decided by the write targets; a
    script that writes without a readable target (open(p, 'w') with a variable) counts if it runs in the brain or
    names a brain path outside private/."""
    try:
        here = isinstance(cwd, str) and bool(cwd) and (Path(cwd).resolve() == brain or brain in Path(cwd).resolve().parents)
    except OSError:
        here = False
    base = Path(cwd).resolve() if here else None
    moves = [(m.start(1), closes(command, m.end()), unquote(m.group(1))) for m in itertools.islice(CHDIR.finditer(command), 100)]
    seen, folders = {}, {}

    def folder(at: int) -> Path | None:
        """Where the command is at this place in its text: cwd, then each `cd` before it. One that cannot be read, and one in
        brackets that are closed again, does not count."""
        key = tuple(to for start, end, to in moves if start < at <= end)
        if key not in folders:
            folders[key] = walked(base or (Path(cwd) if isinstance(cwd, str) and cwd else None), key)
        now = folders[key]
        return now if now and (now == brain or brain in now.parents) else None
    for m in BRAIN_WRITE.finditer(command):
        other = re.search(r"--brain(?:[ \t]{1,5}|=)" + TARGET, m.group(1))
        if not other or inBrain(unquote(other.group(1)), folder(m.start()), brain) is not False:
            return True
    results = set()
    for at, to in writeTargets(command):
        key = (to, folder(at))
        if key not in seen:
            seen[key] = inBrain(*key, brain)
        results.add(seen[key])
    if True in results or (here and None in results):
        return True
    if not CODE_WRITE.search(command) or (results and None not in results):
        return False  # no write call, or every write target is known and outside the brain (or in private/)
    folded = re.sub(r"(?<![\w.])/([a-z])/", r"\1:/", command.replace("\\", "/").lower())
    root = re.escape(normPath(brain.as_posix()).rstrip("/"))
    mentions = ["private" not in posixpath.normpath("/" + m.group(1).lower().strip("/")).split("/")[1:-1]
                for m in re.finditer(root + r"(?![^/\s\"'`;|&<>)])((?:/[^\s\"'`;|&<>)]{0,400})?)", folded)]
    if mentions:  # brain paths in the text (C:/x/brain/..., /c/x/brain/...; not a sibling such as brainBackup)
        return any(mentions)
    last = folder(len(command))
    return last is not None and not fsUtil.isPrivate((last / "x").relative_to(brain).as_posix())


def shellHook(data: dict, brain: Path) -> str | None:
    """A shell command that writes a secret into the brain (see the module doc), or None."""
    command = data["tool_input"].get("command") if isinstance(data.get("tool_input"), dict) else None
    if not isinstance(command, str):
        return None
    found = scan(command)
    if not found or not writesIntoBrain(command, data.get("cwd"), brain):
        return None
    return blockMessage(found)


def hook(data: dict, brain: Path = BRAIN) -> str | None:
    """Reason to block, or None."""
    if isinstance(data, dict) and data.get("tool_name") in SHELL_TOOLS:
        return shellHook(data, brain)
    if not isinstance(data, dict) or data.get("tool_name") not in EDIT_TOOLS:
        return None
    toolInput = data.get("tool_input")
    target = toolInput.get("file_path", toolInput.get("notebook_path")) if isinstance(toolInput, dict) else None
    if not isinstance(target, str):
        return None
    path = Path(target)
    if not path.is_absolute():
        path = Path(data["cwd"] if isinstance(data.get("cwd"), str) else ".") / path
    path = path.resolve()
    if path != brain and brain not in path.parents:
        return None
    if fsUtil.isPrivate(path.relative_to(brain).as_posix()):  # secrets are allowed in private/ (never read by agents)
        return None
    found = scan(written(toolInput))
    if not found:
        return None
    return blockMessage(found)


def blockMessage(found: list[str]) -> str:
    return (f"brain: blocked, this looks like a secret ({', '.join(found)}). Secrets go only into a new file in private/. "
            "Tell the user; put it there or save a placeholder like <secret in private/> instead.")


def main() -> None:
    try:
        reason = hook(json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}"))
    except Exception:  # a broken check must not block the agent
        reason = None
    if reason:
        sys.stderr.write(reason + "\n")
        sys.exit(2)
