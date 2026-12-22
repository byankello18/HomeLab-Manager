import pty, os, sys, time
answers = sys.argv[1:]
pid, fd = pty.fork()
if pid == 0:
    os.chdir("/home/claude/updash2"); os.execvp("bash", ["bash", "/tmp/t/q.sh"])
out = b""; i = 0
while True:
    try: chunk = os.read(fd, 4096)
    except OSError: break
    if not chunk: break
    out += chunk
    if (chunk.rstrip().endswith(b":") ) and i < len(answers):
        time.sleep(0.05); os.write(fd, (answers[i] + "\n").encode()); i += 1
print(out.decode(errors="replace"))
