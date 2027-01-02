Set ws = CreateObject("WScript.Shell")
base = "C:\Users\Administrator\Doubao\chats\2026-12-09\new-chat\site-audit\seo-automation"
ws.CurrentDirectory = base
pyw = "C:\Users\Administrator\AppData\Local\Doubao\User Data\sandbox_runtime\bases\443d029cf52a32ab98529bf54f395ce1\python\pythonw.exe"
ws.Run """" & pyw & """ """ & base & "\scheduler.py""", 0, False
