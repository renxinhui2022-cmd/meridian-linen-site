Set ws = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
base = "C:\Users\Administrator\Doubao\chats\2026-12-09\new-chat\reddit-buyer-radar"
ws.CurrentDirectory = base
If fso.FileExists(base & "\data\radar.paused") Then fso.DeleteFile base & "\data\radar.paused", True
If fso.FileExists(base & "\data\mailer.paused") Then fso.DeleteFile base & "\data\mailer.paused", True
pyw = "C:\Users\Administrator\AppData\Local\Doubao\User Data\sandbox_runtime\bases\ca52cca8393ceb2a8741a52854fa7fa0\python\pythonw.exe"
ws.Run """" & pyw & """ """ & base & "\watchdog.py""", 0, False
ws.Run """C:\Users\Administrator\AppData\Local\Google\Chrome\Application\chrome.exe""", 0, False
