# every alert message from the test system's current state, to read
import sys; sys.path.insert(0, "/home/claude/updash2/server")
import monitor
for i in monitor.issues():
    print(f"{i['level']:4} {i['title']} · {i['text']}")
