@echo off
setlocal
set "DEST=%USERPROFILE%\Downloads\BOT ASSISTANT"
set "URL=https://github.com/UMARMUKTHAR03/bot-assistant.git"
where git >nul 2>&1
if errorlevel 1 (
    echo Install Git for Windows from https://git-scm.com/download/win and try again.
    goto failed
)
if exist "%DEST%\.git" goto update
git clone --branch main --single-branch "%URL%" "%DEST%"
if errorlevel 1 goto failed
goto verify

:update
pushd "%DEST%" || goto failed
git remote get-url origin | findstr /i /l /x /c:"%URL%" /c:"https://github.com/UMARMUKTHAR03/bot-assistant" >nul || goto preserve
for /f "delims=" %%F in ('git status --porcelain') do goto preserve
git fetch origin refs/heads/main:refs/remotes/origin/main || goto preserve
git merge-base --is-ancestor HEAD origin/main || goto preserve
git show-ref --verify --quiet refs/heads/main
if errorlevel 1 (
    git switch -c main --track origin/main || goto preserve
) else (
    git merge-base --is-ancestor main origin/main || goto preserve
    git switch main || goto preserve
)
git merge --ff-only origin/main || goto preserve
git branch --set-upstream-to=origin/main main || goto preserve
popd

:verify
git -C "%DEST%" status --short --branch || goto failed
echo Saved main in "%DEST%"
explorer "%DEST%"
pause
exit /b 0

:preserve
popd
echo Existing checkout needs review. No reset or forced checkout was used.
:failed
echo Could not finish saving the project. Keep any existing files.
pause
exit /b 1
