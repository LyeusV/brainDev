"""core/jsonEdit.py: a changed JSON text keeps everything that did not change letter for letter."""

import copy
import json
import random
import unittest
from tests import helpers  # noqa: F401

from core import jsonEdit


class TestJsonEdit(unittest.TestCase):
    def testOnlyTheChangeIsWritten(self):
        text = '{\r\n\t"b" : [1,2 , 3],\r\n\t"a": {"x":1.50, "y":"\\u00e7"}\r\n}'
        for change, want in (
                (lambda d: d["b"].append(4), text.replace("3]", "3, 4]")),
                (lambda d: d["b"].remove(2), text.replace("1,2 , 3", "1 , 3")),
                (lambda d: d["a"].pop("x"), text.replace('"x":1.50, ', "")),
                (lambda d: d.update(c={"k": []}), text.replace('"}\r\n}', '"},\r\n\t"c": {\r\n\t\t"k": []\r\n\t}\r\n}')),
                (lambda d: None, text)):
            data = json.loads(text)
            change(data)
            self.assertEqual(jsonEdit.patch(text, data), want)

    def testEmptyAndOneLine(self):
        self.assertEqual(jsonEdit.patch("", {"a": 1}), '{\n  "a": 1\n}\n')
        self.assertEqual(jsonEdit.patch("{}", {"a": 1}), '{\n  "a": 1\n}')
        self.assertEqual(jsonEdit.patch('{"b":2}', {"b": 2, "a": {"c": 1}}), '{"b":2, "a": {"c": 1}}')

    def testRandomDocuments(self):
        rnd = random.Random(7)

        def value(depth):
            kind = rnd.randrange(7 if depth else 4)
            if kind < 4:
                return [rnd.randrange(5), rnd.random() < .5, "ş\"\\\n,]}"[rnd.randrange(6):], None][kind]
            if kind == 4:
                return [value(depth - 1) for _ in range(rnd.randrange(4))]
            return {rnd.choice("abcd\"ı"): value(depth - 1) for _ in range(rnd.randrange(4))}

        def change(v):
            if isinstance(v, dict) and v and rnd.random() < .8:
                key = rnd.choice(list(v))
                if rnd.random() < .3:
                    del v[key]
                else:
                    v[key] = change(v[key])
            elif isinstance(v, list) and rnd.random() < .8:
                v.insert(rnd.randrange(len(v) + 1), value(1)) if rnd.random() < .5 or not v else v.pop(rnd.randrange(len(v)))
            else:
                return value(1)
            return v
        for _ in range(1500):
            data = {"k": value(3), "l": value(2)}
            text = json.dumps(data, indent=rnd.choice([None, 1, 4, "\t"]), ensure_ascii=rnd.random() < .5,
                              separators=rnd.choice([(",", ":"), (", ", ": "), (" , ", " : ")]))
            if rnd.random() < .5:
                text = text.replace("\n", "\r\n")
            new = change(copy.deepcopy(data))
            out = jsonEdit.patch(text, new)
            self.assertTrue(jsonEdit.same(json.loads(out), new), (text, new, out))
            more = {**data, "ours": {"x": [1]}}
            self.assertEqual(jsonEdit.patch(jsonEdit.patch(text, more), data), text)


if __name__ == "__main__":
    unittest.main()
