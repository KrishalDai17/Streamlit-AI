@echo off
cd /d D:\MoneyStoriesAI
if not exist ".venv\Scripts\activate.bat" (
    echo [ERROR] Virtual environment not found at D:\MoneyStoriesAI\.venv
    echo Run: python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)
call ".venv\Scripts\activate.bat"
echo Starting MoneyStories AI Dashboard...
streamlit run app.py
