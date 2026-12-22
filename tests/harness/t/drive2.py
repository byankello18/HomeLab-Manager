import pty, os, sys, time
args = sys.argv[1:]; extra = []
if args and args[0].startswith("--"): extra = [args.pop(0)]
pid, fd = pty.fork()
if pid == 0: os.execvp("bash", ["bash", "/tmp/t/q.sh"] + extra)
out = b""; i = 0
while True:
    try: chunk = os.read(fd, 4096)
    except OSError: break
    if not chunk: break
    out += chunk
    if chunk.rstrip().endswith(b":") and i < len(args):
        time.sleep(0.05); os.write(fd, (args[i] + "\n").encode()); i += 1
print(out.decode(errors="replace").strip())
