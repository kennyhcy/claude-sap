@echo off
@cls

REM Environment variables are expected to be configured at the user/system
REM level (Windows user environment variables). Nothing is injected here.

setlocal

REM Open the current working directory in Explorer.
REM start "" explorer "%CD%"

call claude
