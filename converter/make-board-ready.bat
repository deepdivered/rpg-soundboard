@echo off
setlocal
rem Drag MP3s (or other audio files) onto this file.
rem It makes board-ready copies in a "board-ready" folder next to them.
rem File names stay the same, so button numbers like "05 roar" still work.
rem Change CHANNELS to 2 if the board runs CircuitPython 9 or older.
set CHANNELS=1
set RATE=22050

where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo ffmpeg is not installed, so nothing was converted.
  echo Open Command Prompt and run:  winget install Gyan.FFmpeg
  echo Then close this window and drop the files again.
  pause
  exit /b 1
)
if "%~1"=="" (
  echo Drag audio files onto this file to convert them.
  pause
  exit /b 0
)

set COUNT=0
set FAILED=0
:next
if "%~1"=="" goto done
if not exist "%~dp1board-ready" mkdir "%~dp1board-ready"
echo Converting %~nx1
ffmpeg -hide_banner -loglevel error -y -i "%~1" -vn -map_metadata -1 -ac %CHANNELS% -ar %RATE% -b:a 128k -id3v2_version 0 -write_id3v1 0 "%~dp1board-ready\%~n1.mp3"
if errorlevel 1 (set /a FAILED+=1) else (set /a COUNT+=1)
shift
goto next

:done
echo.
echo Done: %COUNT% converted, %FAILED% failed.
echo The copies are in the board-ready folder next to your files.
echo Copy them into the samples folder on the board.
pause
