"""Arabic, screen-reader friendly web front end for OpenManus (text only)."""
import asyncio, hmac, json, os, time, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KEY = os.getenv("VENICE_API_KEY", "")
MODEL = os.getenv("LLM_MODEL", "deepseek-v4-1-flash")
BASE = os.getenv("OPENAI_BASE_URL", "https://api.venice.ai/api/v1")
PASSWORD = os.getenv("ACCESS_PASSWORD", "")
MAX_STEPS = int(os.getenv("MAX_STEPS", "10"))
DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "15"))

(ROOT / "config").mkdir(exist_ok=True)
(ROOT / "config" / "config.toml").write_text(
    f'[llm]\nmodel = "{MODEL}"\nbase_url = "{BASE}"\napi_key = "{KEY}"\n'
    f'max_tokens = 2048\ntemperature = 0.3\n\n[daytona]\ndaytona_api_key = "unused"\n', encoding="utf-8")
os.environ.pop("VENICE_API_KEY", None)

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from app.agent.toolcall import ToolCallAgent
from app.tool import ToolCollection, WebSearch
from app.tool.base import BaseTool
from app.schema import AgentState


class FinalAnswer(BaseTool):
    name: str = "final_answer"
    description: str = "Give the final answer to the user in Arabic, as plain text, then finish."
    parameters: dict = {"type": "object", "properties": {
        "answer": {"type": "string", "description": "The full final answer in Arabic, plain text, no tables, no images."}},
        "required": ["answer"]}

    async def execute(self, answer: str) -> str:
        return answer


SYSTEM = (
    "أنت وكيل ذكي يخدم مستخدما كفيفا يستخدم قارئ الشاشة. اكتب بالعربية الواضحة (لهجة مبسطة أو فصحى بسيطة). "
    "ممنوع الجداول والصور والروابط الطويلة والرموز التزيينية. استخدم جملا قصيرة وقوائم مرقمة بسيطة. "
    "استخدم أداة web_search مع fetch_content=true عندما تحتاج معلومات حديثة أو من صفحة رسمية. "
    "لا تخترع معلومات، وقل بصراحة إذا لم تجدها. لا تحاول تنفيذ أي شراء أو دفع أو تسجيل دخول. "
    "عند الانتهاء استدع final_answer مرة واحدة بالجواب الكامل."
)
NEXT = "تابع الخطوة التالية بإيجاز، وعندما يكتمل الجواب استدع final_answer."

state = {"busy": False, "tasks": {}, "day": "", "count": 0}


class Req(BaseModel):
    task: str


def check(pw):
    if PASSWORD and not hmac.compare_digest((pw or "").encode(), PASSWORD.encode()):
        raise HTTPException(401, "كلمة السر غير صحيحة")


def label(m):
    out = []
    for tc in (m.tool_calls or []):
        try:
            a = json.loads(tc.function.arguments or "{}")
        except Exception:
            a = {}
        if tc.function.name == "web_search":
            out.append("أبحث في الإنترنت عن: " + str(a.get("query", "")))
        elif tc.function.name == "final_answer":
            out.append("أكتب الجواب النهائي")
        else:
            out.append("أنفذ أداة: " + tc.function.name)
    return out


async def run_task(tid, text):
    t = state["tasks"][tid]
    agent = ToolCallAgent(
        name="OpenManus", system_prompt=SYSTEM, next_step_prompt=NEXT,
        available_tools=ToolCollection(WebSearch(), FinalAnswer()),
        special_tool_names=["final_answer"], max_steps=MAX_STEPS)
    t["agent"] = agent
    try:
        await asyncio.wait_for(agent.run(text), timeout=420)
        ans = ""
        for m in agent.memory.messages:
            for tc in (m.tool_calls or []):
                if tc.function.name == "final_answer":
                    try:
                        ans = json.loads(tc.function.arguments).get("answer", "")
                    except Exception:
                        pass
        if not ans:
            for m in reversed(agent.memory.messages):
                if m.role == "assistant" and m.content:
                    ans = m.content
                    break
        t["answer"] = ans or "ما قدرت أكمل المهمة. جرب صياغة أبسط."
        t["status"] = "done"
    except Exception as e:
        t["status"] = "error"
        t["answer"] = "صار خطأ أثناء التنفيذ: " + str(e)[:200]
    finally:
        state["busy"] = False


api = FastAPI()


@api.get("/api/health")
def health():
    return {"ok": True}


@api.post("/api/task")
async def create(r: Req, x_access_password: str = Header(default=None)):
    check(x_access_password)
    text = r.task.strip()[:2000]
    if not text:
        raise HTTPException(400, "اكتب المهمة أولا")
    day = time.strftime("%Y-%m-%d")
    if state["day"] != day:
        state["day"], state["count"] = day, 0
    if state["count"] >= DAILY_LIMIT:
        raise HTTPException(429, "وصلت الحد اليومي للمهام حفاظا على الرصيد. جرب بكرة.")
    if state["busy"]:
        raise HTTPException(409, "فيه مهمة شغالة الحين. انتظر لين تخلص.")
    state["busy"] = True
    state["count"] += 1
    tid = uuid.uuid4().hex[:8]
    state["tasks"][tid] = {"status": "running", "answer": "", "agent": None}
    asyncio.create_task(run_task(tid, text))
    return {"id": tid}


@api.get("/api/task/{tid}")
async def get(tid: str, x_access_password: str = Header(default=None)):
    check(x_access_password)
    t = state["tasks"].get(tid)
    if not t:
        raise HTTPException(404, "المهمة غير موجودة")
    steps = []
    if t["agent"]:
        for m in t["agent"].memory.messages:
            if m.role == "assistant":
                steps += label(m)
    return {"status": t["status"], "answer": t["answer"], "steps": steps}


@api.get("/api/info")
def info():
    return {"password_required": bool(PASSWORD)}


PAGE = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>وكيل أوبن مانوس</title>
<style>body{font-family:system-ui,sans-serif;max-width:46rem;margin:1rem auto;padding:0 1rem;font-size:1.15rem;line-height:1.8}
label{display:block;margin-top:1rem;font-weight:bold}input,textarea{width:100%;font-size:1.1rem;padding:.6rem;box-sizing:border-box}
button{font-size:1.15rem;padding:.7rem 1.2rem;margin-top:1rem}#answer{white-space:pre-wrap;border:2px solid #000;padding:1rem;margin-top:1rem}</style></head><body>
<a href="#main" style="position:absolute;right:-999px" onfocus="this.style.right=0">انتقل إلى المحتوى</a>
<main id="main"><h1>وكيل أوبن مانوس</h1>
<form id="f"><div id="pwbox"><label for="pw">كلمة السر</label><input id="pw" type="password" autocomplete="current-password"></div>
<label for="task">اكتب مهمتك</label><textarea id="task" rows="5"></textarea>
<button type="submit" id="go">ابدأ التنفيذ</button></form>
<p id="status" role="status" aria-live="polite"></p>
<div id="stepsbox" hidden><h2>الخطوات</h2><ol id="steps"></ol></div>
<div id="ansbox" hidden><h2 id="anshead" tabindex="-1">الجواب</h2><div id="answer"></div><button type="button" id="copy">نسخ الجواب</button></div>
</main><script>
const $=id=>document.getElementById(id);let pw=sessionStorage.getItem('pw')||'';
$('pw').value=pw;
function say(t){$('status').textContent=t}
async function call(url,opt={}){opt.headers=Object.assign({'Content-Type':'application/json','X-Access-Password':$('pw').value},opt.headers||{});
const r=await fetch(url,opt);const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.detail||('خطأ '+r.status));return j}
$('f').onsubmit=async e=>{e.preventDefault();sessionStorage.setItem('pw',$('pw').value);
$('ansbox').hidden=true;$('stepsbox').hidden=true;$('go').disabled=true;say('جاري البدء، الموقع ممكن يحتاج دقيقة ليصحى');
try{const j=await call('/api/task',{method:'POST',body:JSON.stringify({task:$('task').value})});say('بدأت المهمة');poll(j.id,0)}
catch(err){say(err.message);$('go').disabled=false}};
async function poll(id,n){try{const j=await call('/api/task/'+id);
if(j.steps.length!==n){$('stepsbox').hidden=false;$('steps').innerHTML='';j.steps.forEach(s=>{const li=document.createElement('li');li.textContent=s;$('steps').appendChild(li)});say('الخطوة '+j.steps.length+': '+j.steps[j.steps.length-1]);n=j.steps.length}
if(j.status==='running'){setTimeout(()=>poll(id,n),3000);return}
$('go').disabled=false;$('answer').textContent=j.answer;$('ansbox').hidden=false;say('انتهت المهمة. الجواب جاهز');$('anshead').focus()}
catch(err){say(err.message);$('go').disabled=false}}
$('copy').onclick=async()=>{await navigator.clipboard.writeText($('answer').textContent);say('تم نسخ الجواب')};
</script></body></html>"""


@api.get("/", response_class=HTMLResponse)
def index():
    return PAGE
