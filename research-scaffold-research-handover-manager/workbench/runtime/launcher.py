"""Double-click entry point. Dependencies stay in this installation."""
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from urllib.request import ProxyHandler, build_opener
import venv
import webbrowser

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('SCAFFOLD_DATA',ROOT/'var')).resolve()
DATA_TOKEN=hashlib.sha256(str(DATA).encode()).hexdigest()[:24]
RELEASE='research-scaffold-2.0'
release_files=[*ROOT.glob('*.py'),*ROOT.glob('tools/*.py'),*ROOT.glob('static/*'),ROOT/'requirements.txt']
release_hash=hashlib.sha256()
for path in sorted(p for p in release_files if p.is_file()):
    release_hash.update(path.relative_to(ROOT).as_posix().encode())
    release_hash.update(b'\0'+path.read_bytes()+b'\0')
BUILD=release_hash.hexdigest()[:12]
TOKEN=DATA_TOKEN+'-'+RELEASE+'-'+BUILD
LOOPBACK='127.0.0.1'
OPENER=build_opener(ProxyHandler({}))

def installed():
    for line in (ROOT/'requirements.txt').read_text().splitlines():
        name,version=line.split('==')
        try:
            if importlib.metadata.version(name)!=version: return False
        except importlib.metadata.PackageNotFoundError:
            return False
    return True

def open_page(url):
    if not os.getenv('SCAFFOLD_NO_BROWSER'):
        webbrowser.open(url+'?build='+BUILD)

def instance_token(url):
    try:
        with OPENER.open(url+'api/instance',timeout=.5) as reply:
            return json.load(reply).get('instance')
    except (OSError,ValueError):
        return None

def serve():
    import uvicorn
    os.chdir(ROOT)
    os.environ['SCAFFOLD_INSTANCE']=TOKEN
    os.environ['SCAFFOLD_BUILD']=BUILD
    DATA.mkdir(parents=True,exist_ok=True)
    # One local port per data directory. Different copies can run independently.
    port_file=DATA/'local-port'
    if port_file.exists():
        try:
            previous=int(port_file.read_text())
            if 1<=previous<=65535:
                url=f'http://{LOOPBACK}:{previous}/'
                active=instance_token(url)
                if active==TOKEN:
                    open_page(url)
                    print('科研交接版 2.0 · '+BUILD+'\n'+url,flush=True)
                    return
                if isinstance(active,str) and (active==DATA_TOKEN or active.startswith(DATA_TOKEN+'-')):
                    raise RuntimeError('该数据目录的旧版工作台仍在运行。请关闭旧版启动窗口，再打开本版启动脚本。')
        except ValueError:
            pass
    with socket.socket() as sock:
        try: sock.bind((LOOPBACK,8765))
        except OSError: sock.bind((LOOPBACK,0))
        port=sock.getsockname()[1]
        url=f'http://{LOOPBACK}:{port}/'
        port_file.write_text(str(port))
        print('[3/3] 科研支架已启动。请保留此窗口。\n科研交接版 2.0 · '+BUILD+'\n'+url,flush=True)
        def on_ready():
            ready_until=time.monotonic()+600
            while time.monotonic()<ready_until:
                if instance_token(url)==TOKEN:
                    open_page(url)
                    return
                time.sleep(.25)
        threading.Thread(target=on_ready,daemon=True).start()
        uvicorn.Server(uvicorn.Config('app:app',log_level='warning')).run(sockets=[sock])

def main():
    print('[1/3] 检查 Python 版本与项目依赖…',flush=True)
    if sys.version_info<(3,10): raise RuntimeError('请安装 Python 3.10 或更新版本，再双击启动。')
    if installed():
        print('[2/3] 依赖已就绪。',flush=True)
        serve()
        return
    env=ROOT/'.venv'
    exe=env/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not exe.exists():
        print('[2/3] 首次使用，正在创建项目专用运行环境…',flush=True)
        venv.EnvBuilder(with_pip=True).create(env)
    spec=hashlib.sha256((ROOT/'requirements.txt').read_bytes()).hexdigest()
    stamp=env/'scaffold-dependencies'
    if not stamp.exists() or stamp.read_text()!=spec or Path(sys.prefix).resolve()==env.resolve():
        print('[2/3] 首次安装或修复依赖，需要网络连接…',flush=True)
        subprocess.run([str(exe),'-m','pip','install','-r',str(ROOT/'requirements.txt')],check=True)
        stamp.write_text(spec)
    print('[2/3] 项目环境就绪。',flush=True)
    subprocess.run([str(exe),str(Path(__file__).resolve()),'--serve'],check=True)

if __name__=='__main__':
    try:
        if '--serve' in sys.argv and installed(): serve()
        else: main()
    except (RuntimeError,OSError,subprocess.CalledProcessError) as error:
        print('启动失败：'+str(error),file=sys.stderr)
        sys.exit(1)
