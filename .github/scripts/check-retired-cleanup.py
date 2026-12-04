"""Validate cleanup against the unchanged main revision."""
import json, subprocess, sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
baseline,current,output=(Path(p).resolve() for p in sys.argv[1:4])
output.mkdir(parents=True,exist_ok=True)
def run(name,cwd,command):
 result=subprocess.run(command,cwd=cwd,capture_output=True,text=True)
 (output/(name+'.log')).write_text(result.stdout+result.stderr)
 print(f'{name}: exit {result.returncode}')
 if result.returncode:print((result.stdout+result.stderr)[-6000:])
 return result.returncode
def cases(path):
 if not path.exists():raise RuntimeError(f'Missing test report {path}')
 tests=ET.parse(path).getroot().findall('.//testcase')
 failures={t.get('classname','')+'::'+t.get('name','') for t in tests if t.find('failure') is not None or t.find('error') is not None}
 return len(tests),failures
for label,folder in (('before',baseline),('after',current)):
 run('pytest-'+label,folder,[sys.executable,'-m','pytest','-q','tests','--continue-on-collection-errors','--junitxml='+str(output/(label+'.xml'))])
bc,bf=cases(output/'before.xml');ac,af=cases(output/'after.xml')
regressions=sorted(af-bf)
summary={'before':{'tests':bc,'failures':sorted(bf)},'after':{'tests':ac,'failures':sorted(af)},'newFailures':regressions}
(output/'test-comparison.json').write_text(json.dumps(summary,indent=2))
print('Python test comparison:',json.dumps(summary,ensure_ascii=False))
targeted=run('cleanup-python',current,[sys.executable,'-m','pytest','-q','tests/test_run_status.py','tests/test_daily_market_status_sectors.py','tests/test_health_check.py','tests/test_gmail_notification.py'])
node=run('frontend',current,['node','--test','tests/test_macro_calendar_frontend.mjs','tests/test_x_copy.mjs'])
class Resources(HTMLParser):
 def __init__(self):super().__init__();self.urls=[]
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag=='script' and a.get('src'):self.urls.append(a['src'])
  if tag=='link' and a.get('rel')=='stylesheet' and a.get('href'):self.urls.append(a['href'])
problems=[]
for html in current.rglob('*.html'):
 if '.git' in html.parts or html.relative_to(current).parts[0]=='_layouts':continue
 body=html.read_text();parser=Resources();parser.feed(body)
 for url in parser.urls:
  parsed=urlsplit(url)
  if parsed.scheme or parsed.netloc or '{{' in url:continue
  if not (html.parent/unquote(parsed.path)).is_file():problems.append(f'{html.relative_to(current)} -> {url}')
 if 'href="macro-brief/' in body or 'href="../macro-brief/' in body:problems.append('Retired navigation: '+str(html.relative_to(current)))
for name in ('.github/workflows/build-macro-brief.yml','macro-brief','scripts/publish_x_post.py','scripts/watch_market_briefing_run.py'):
 path=current/name
 if path.is_file() or path.is_dir() and any(path.iterdir()):problems.append('Retired file remains: '+name)
preserved=[]
for path in baseline.rglob('*'):
 if not path.is_file() or '.git' in path.parts:continue
 relative=path.relative_to(baseline);name=relative.as_posix()
 if name.startswith(('briefings/','markets/','countries/')) or '/archive/' in name or '/run-receipts/' in name:
  target=current/relative
  if not target.is_file() or target.read_bytes()!=path.read_bytes():problems.append('Preserved content changed: '+name)
  preserved.append(name)
 elif name.startswith('data/world-notes/run-logs/'):
  target=current/name.replace('data/world-notes/run-logs/','archive/world-notes-run-logs/',1)
  if not target.is_file() or target.read_bytes()!=path.read_bytes():problems.append('Moved history changed: '+name)
print(f'Preserved {len(preserved)} content/archive files; broken references:',problems)
if regressions or af or targeted or node or problems:raise SystemExit(1)
print('Cleanup validation passed.')
