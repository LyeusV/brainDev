@setlocal & set "NoDefaultCurrentDirectoryInExePath=1" & python "%~dp0brain.py" %* & call exit /b %%errorlevel%%
