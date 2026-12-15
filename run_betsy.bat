@echo off
cd /d "C:\Users\Favour\OneDrive - Office 365 Fontys\School\SEMESTER 4\Betsy\betsy\Betsy"
if not exist logs mkdir logs
set PYTHONUNBUFFERED=1
set PYTHONIOENCODING=utf-8
.venv\Scripts\python.exe betsy\betsy.py >> logs\betsy.log 2>&1