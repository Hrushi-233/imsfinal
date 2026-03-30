import os
import sys
import webbrowser
import time

def main():
    print("\n" + "="*40)
    print("INVENTORY PRO IS STARTING...")
    print("="*40)
    
    # Simple instructions
    print("\n1. Make sure your MySQL database is active.")
    print("2. Server address: http://localhost:3001")
    
    # Try to open the browser automatically
    print("\nOpening your browser...")
    time.sleep(2)
    webbrowser.open("http://localhost:3001/login")
    
    # Run the Flask app
    print("\nKeep this terminal open while using the app.")
    print("Press Ctrl+C to stop.")
    
    os.system(f"{sys.executable} app.py")

if __name__ == "__main__":
    main()
