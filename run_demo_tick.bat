@echo off
cd /d "C:\Users\Favour\OneDrive - Office 365 Fontys\School\SEMESTER 4\Betsy\betsy\Betsy"
if not exist logs mkdir logs
set PYTHONUNBUFFERED=1
set PYTHONIOENCODING=utf-8
.venv\Scripts\python.exe betsy\webshop.py next >> logs\demo.log 2>&1
.venv\Scripts\python.exe betsy\betsy.py >> logs\demo.log 2>&1