"""The one HTML page frame of agent-ops (ADR 0020 S7): the skill catalog and the agent view share it."""

from __future__ import annotations

import html

STYLE = """
:root{color-scheme:light;--forest:#0E3B2A;--ink:#0E2A20;--accent:#1A7A50;--mint:#7FD8A8;--tint:#E3F2E9;--ground:#F4F8F5;--line:#DCE7E0;--m1:#3A4F45;--m2:#5A7266;--bad:#9B2C1F;--warn:#7A5200}
*{box-sizing:border-box}body{margin:0;background:var(--ground);color:var(--ink);font:16px/1.55 Inter,system-ui,sans-serif}
a{color:var(--accent)}a:hover{color:#0F5132}code,pre,.mono{font-family:'JetBrains Mono',ui-monospace,monospace}
h1,h2,h3,.brand{font-family:'Space Grotesk',Inter,system-ui,sans-serif}
.wrap{max-width:1280px;margin:0 auto;padding:0 32px}
header{background:#fff;border-bottom:1px solid var(--line)}header .wrap{padding-top:14px;padding-bottom:14px;display:flex;flex-wrap:wrap;align-items:center;gap:20px}
.brand{font-weight:700;font-size:20px;color:var(--ink);text-decoration:none;display:flex;align-items:center;gap:10px}
.logo{width:34px;height:34px;border-radius:9px;background:var(--forest);display:inline-flex;align-items:center;justify-content:center}
nav{display:flex;flex-wrap:wrap;gap:4px;flex:1 1 auto}nav a{padding:10px 14px;border-radius:8px;text-decoration:none;font-weight:500;color:var(--m1);min-height:44px;display:inline-flex;align-items:center}
nav a[aria-current=page]{color:#0F5132;background:var(--tint);font-weight:600}
input[type=search]{height:44px;width:220px;padding:0 14px;border:1px solid #C9D8CF;border-radius:10px;font:inherit;background:#F7FAF8;color:var(--ink)}
.hero{padding:48px 0 36px;display:flex;flex-wrap:wrap;gap:36px;align-items:stretch}.hero>div{flex:1 1 440px;min-width:0}
.pill{display:inline-flex;align-items:center;gap:8px;padding:6px 12px;border-radius:999px;background:var(--tint);color:#0F5132;font-size:13px;font-weight:600}
.pill i{width:8px;height:8px;border-radius:50%;background:var(--accent)}
h1{margin:14px 0;font-size:clamp(34px,5vw,54px);line-height:1.06;letter-spacing:-.025em}.lead{font-size:18px;color:var(--m1);max-width:560px;margin:0 0 18px}
.btn{display:inline-flex;align-items:center;gap:8px;min-height:48px;padding:0 22px;border-radius:10px;background:var(--accent);color:#fff;text-decoration:none;font-weight:600}.btn.alt{background:#fff;color:var(--ink);border:1px solid #C9D8CF}
.stats{background:var(--forest);border-radius:20px;padding:28px;display:flex;flex-direction:column;gap:18px;color:#CFEADB}
.stats h2{margin:0;font-size:13px;letter-spacing:.08em;text-transform:uppercase;font-weight:600}
.statgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:10px}.stat{background:#164A37;border-radius:12px;padding:12px 14px}
.stat b{display:block;color:#fff;font:600 24px 'Space Grotesk',sans-serif}.stat span{font-size:12px}
.band{background:#fff;border-top:1px solid var(--line);border-bottom:1px solid var(--line)}.sect{padding-top:44px;padding-bottom:44px}
h2.t{margin:0;font-size:30px;letter-spacing:-.015em}.sub{margin:6px 0 20px;color:var(--m1);max-width:660px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:22px}
.chip{min-height:40px;padding:0 16px;border-radius:999px;border:1px solid #C9D8CF;background:#fff;color:var(--ink);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.chip[aria-pressed=true]{background:var(--forest);border-color:var(--forest);color:#fff}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px}
.card{border:1px solid var(--line);border-radius:16px;padding:20px;display:flex;flex-direction:column;gap:14px;background:#FBFDFC}
.card .top{display:flex;gap:14px;align-items:flex-start}.ico{width:46px;height:46px;flex:none;border-radius:12px;background:var(--forest);display:flex;align-items:center;justify-content:center}
.card h3{margin:0;font:500 16px 'JetBrains Mono',monospace;overflow-wrap:anywhere}.card .meta{font-size:13px;color:var(--m2)}
.ver{margin-left:auto;font:12px 'JetBrains Mono',monospace;padding:4px 8px;border-radius:6px;background:var(--tint);color:#0F5132}
.card p{margin:0;font-size:14px;color:var(--m1);flex:1}
.ev{border-radius:12px;padding:12px 14px;border:1px solid var(--line);background:#fff}.ev.passed{background:var(--tint);border-color:#BFE0CC}.ev.failed{border-color:#E7B8B1;background:#FDF3F1}.ev.stale,.ev.incomplete{border-color:#EAD39A;background:#FFF9E8}
.ev .row{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:13px;font-weight:600}
.badge{font-size:12px;padding:3px 9px;border-radius:999px;border:1px solid currentColor;white-space:nowrap}.passed .badge{color:#0F5132}.failed .badge{color:var(--bad)}.stale .badge,.incomplete .badge{color:var(--warn)}.untested .badge{color:var(--m2)}
.dom{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}.dom span{font-size:12px;padding:3px 8px;border-radius:6px;background:#fff;color:#0F5132;border:1px solid #DCE7E0}.dom span.no{color:var(--bad)}
.ev small{display:block;margin-top:8px;font:12px 'JetBrains Mono',monospace;color:var(--m1);overflow-wrap:anywhere}.ev .note{font-size:12px;color:var(--m1);margin-top:6px}
.model{margin-top:12px;font-size:12px;display:flex;justify-content:space-between;gap:8px;align-items:center}.mstate{font-weight:600}.mstate.passed{color:#0F5132}.mstate.failed{color:var(--bad)}.mstate.stale,.mstate.incomplete{color:var(--warn)}
.uplift{margin-top:8px;font-size:12px;color:var(--m1)}.uplift.up b{color:#0F5132}.uplift.flat b{color:var(--warn)}
.dl{display:inline-flex;align-items:center;min-height:44px;padding:0 14px;border-radius:10px;background:var(--forest);color:#fff;text-decoration:none;font-size:14px;font-weight:600}.dl:hover{color:#fff;background:#164A37}
.actions{display:flex;justify-content:space-between;align-items:center;gap:8px;padding-top:12px;border-top:1px solid #E6EEE9}.actions small{font:11px 'JetBrains Mono',monospace;color:var(--m2);overflow-wrap:anywhere}
.label{font-size:12px;color:var(--m2);margin-bottom:6px}.tags{display:flex;gap:6px;flex-wrap:wrap}.tags span{font-size:12px;font-weight:500;padding:4px 8px;border-radius:6px;background:#EEF4F0;color:#2E4A3D}
.steps{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px}
.steps li{background:#fff;border:1px solid var(--line);border-radius:16px;padding:20px}.steps li.dark{background:var(--forest);border-color:var(--forest);color:#CFEADB}.steps li.dark h3{color:#fff}
.steps h3{margin:0 0 8px;font-size:18px}.steps p{margin:0;font-size:14px;color:var(--m1)}.steps .dark p{color:#CFEADB}.steps .n{font:600 14px 'Space Grotesk',sans-serif;color:var(--m2)}
pre{margin:0;padding:14px 16px;border-radius:12px;background:var(--ink);color:#D8F0E2;font-size:13px;overflow-x:auto}.inst{display:grid;gap:14px;max-width:760px}
footer{padding:28px 0 40px;color:var(--m2);font-size:13px}
.empty{color:var(--m1)}[hidden]{display:none!important}
@media (max-width:640px){.wrap{padding:0 16px}input[type=search]{width:100%}}
.agents{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:16px}
.agents article{background:#fff;border:1px solid var(--line);border-radius:16px;padding:20px}
.agents h2{font-size:18px;margin:0}.agents .meta{color:var(--m2);font-size:13px;margin:2px 0 10px}
.agents dl{display:grid;grid-template-columns:max-content 1fr;gap:2px 12px;margin:10px 0;font-size:13px}.agents dt{color:var(--m2)}.agents dd{margin:0;overflow-wrap:anywhere}
.agents ul{margin:4px 0 0;padding-left:18px}.state{display:inline-block;font-size:12px;font-weight:600;padding:1px 9px;border-radius:999px;border:1px solid currentColor}
.verified{color:#0F5132}.failed{color:var(--bad)}.unverified{color:var(--warn)}
"""

SCRIPT = """
(function(){var q=document.getElementById('search'),cards=[].slice.call(document.querySelectorAll('.card[data-coll]')),chips=[].slice.call(document.querySelectorAll('.chip')),coll='all';
function apply(){var t=(q&&q.value||'').toLowerCase();cards.forEach(function(c){var ok=(coll==='all'||c.dataset.coll===coll)&&(!t||c.dataset.text.indexOf(t)>-1);c.hidden=!ok});
var n=cards.filter(function(c){return !c.hidden}).length,e=document.getElementById('none');if(e)e.hidden=n>0}
if(q)q.addEventListener('input',apply);chips.forEach(function(b){b.addEventListener('click',function(){coll=b.dataset.coll;chips.forEach(function(x){x.setAttribute('aria-pressed',x===b)});apply()})})})();
"""

LOGO = ('<svg width="34" height="34" viewBox="0 0 34 34" fill="none" aria-hidden="true"><rect width="34" height="34" rx="9" fill="#0E3B2A"/>'
        '<circle cx="17" cy="17" r="4" fill="#7FD8A8"/><circle cx="8.5" cy="10" r="2.4" stroke="#7FD8A8" stroke-width="1.6"/>'
        '<circle cx="25.5" cy="10" r="2.4" stroke="#7FD8A8" stroke-width="1.6"/><circle cx="17" cy="27" r="2.4" stroke="#7FD8A8" stroke-width="1.6"/>'
        '<path d="M10.5 11.4 14 14.6M23.5 11.4 20 14.6M17 21v3.6" stroke="#7FD8A8" stroke-width="1.6" stroke-linecap="round"/></svg>')
DOC_ICON = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#7FD8A8" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/></svg>')
SHIELD = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
          '<path d="M12 3 4 6v6c0 4.5 3.4 8.3 8 9 4.6-.7 8-4.5 8-9V6z"/></svg>')

esc = html.escape


def shell(title: str, body: str, active: str, *, script: bool = False, search: bool = False, nav: bool = True) -> str:
    """The page frame of every portal page. Without ``nav`` there is no skill catalog to link to, so no menu."""
    nav = "".join(
        f'<a href="{href}"' + (' aria-current="page"' if key == active else "") + f">{label}</a>"
        for key, href, label in (("skills", "./", "Skills"), ("agents", "agents.html", "Agents"))
    ) if nav else ""
    box = '<input id="search" type="search" placeholder="Search skills…" aria-label="Search skills">' if search else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{esc(title)}</title><style>{STYLE}</style></head><body>"
            f'<header><div class="wrap"><a class="brand" href="./">{LOGO}Agent-suite</a><nav aria-label="Main">{nav}</nav>{box}</div></header>'
            f"{body}" + (f"<script>{SCRIPT}</script>" if script else "") + "</body></html>\n")
