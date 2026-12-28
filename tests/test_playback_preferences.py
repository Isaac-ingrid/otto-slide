"""Regression coverage for independently controlling transitions and entrances."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from _brief import route, paginate
from _template_styles import describe
from _quick_profile import read_defaults
import _personal as store
import quick_start as quick
import templates

PINE = str(ROOT/"assets/annual/pine.otto.json")


class PlaybackPreferences(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ,OTTO_SLIDE_HOME=temp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_cut_preserves_entrances(self):
        for text in ("不要转场","无转场","关闭页面转场","转场关闭","不需要转场","切页别加动画",
                     "切换页面时不要动画","把翻页动画关掉","翻页直接切换","硬切"):
            with self.subTest(text=text):
                self.assertEqual(describe(text),{"transition":"无"})
                self.assertEqual(route(text,defaults={"motion":"增强"})["motion"],"增强")
                self.assertEqual(route(text,transition="推入")["transition"],"推入")

    def test_language_and_explicit_overrides(self):
        defaults = {"motion":"增强","transition":"推入"}
        for text,transition,motion in (
            ("不要转场，页内动效还是保留","无","增强"),
            ("只保留转场","推入","无"),
            ("只关闭转场","无","增强"),
            ("只关页内动效","推入","无"),
            ("保留转场，不要动画","推入","无"),
            ("只要页内动画","无","增强"),
            ("页面切换用淡入淡出，页内动效克制","淡入淡出","轻量"),
            ("转场：关闭，页内动效：标准","无","标准"),
            ("转场改成推入，页内元素不要动","推入","无"),
            ("页内动效关闭","推入","无"),
            ("页内动效和转场都关掉","无","无"),
            ("不要太多动效","推入","轻量"),
            ("转场选「无」，页内动效选「标准」","无","标准"),
            ("完全静态","无","无"),
            ("走简洁风格","推入","增强"),
        ):
            with self.subTest(text=text):
                p = route(text,defaults=defaults)
                self.assertEqual((p["transition"],p["motion"]),(transition,motion))
                spec = {**defaults,**describe(text,defaults)}
                self.assertEqual((spec["transition"],spec["motion"]),(transition,motion))
        p=route("完全静态",motion="增强",transition="淡入淡出")
        self.assertEqual((p["transition"],p["motion"]),("淡入淡出","增强"))
        p=route("工作汇报：不要转场是客户意见",content="关闭页内动画",defaults=defaults)
        self.assertEqual((p["transition"],p["motion"]),("推入","增强"))

    def test_setting_labels_are_not_document_text(self):
        brief="转场：关闭，页内动效：标准"
        _, scaffold = paginate(brief,"",route(brief))
        self.assertTrue(scaffold)
        pages, scaffold = paginate(brief+"：首次签约 25 家门店。","",route(brief))
        self.assertFalse(scaffold)
        self.assertIn("首次签约 25 家门店。",str(pages))
        self.assertNotIn("页内动效",str(pages))

    def test_legacy_and_new_templates(self):
        with redirect_stdout(io.StringIO()):
            templates.main(["save","A","--base",PINE,"--brief","不要转场"])
            templates.main(["save","B","--base","A","--motion","增强"])
            templates.main(["save","C","--base","B","--transition","推入","--brief","关掉页内动效"])
        for name,t,m in ((PINE,"轻量","轻量"),("A","无","轻量"),("B","无","增强"),("C","推入","无")):
            with redirect_stdout(io.StringIO()) as output:
                quick.main(["--template",name,"--brief","经营月报","--plan-only"])
            p = json.loads(output.getvalue())
            self.assertEqual((p["transition"],p["motion"]),(t,m))
        self.assertEqual(store.load("B")["transition"],"无")
        old = route("",defaults={"motion":"无"})
        self.assertEqual(old["transition"],"无")

    def test_remember_each_channel(self):
        cmd = ["--remember","--out-dir",str(self.root/"out")]
        with patch.object(quick,"build",return_value={"warnings":[]}), redirect_stdout(io.StringIO()):
            quick.main(cmd+["--brief","不要转场"])
            self.assertEqual(read_defaults(),{"transition":"无"})
            quick.main(cmd+["--brief","页内动效增强"])
            self.assertEqual(read_defaults(),{"transition":"无","motion":"增强"})
            quick.main(cmd+["--transition","推入","--brief","工作汇报"])
            self.assertEqual(read_defaults(),{"transition":"推入","motion":"增强"})

    def test_specialized_decks_use_their_native_transition_durations(self):
        from _annual_styles import STYLES
        from _study_timing import PROFILES
        from _transitions import sample_transition_xml, edition_lead
        profiles = [("annual/"+row[0],14) for row in STYLES]
        profiles += [("study/"+name,8) for name in PROFILES]
        profiles += [(name,8) for name in ("clay","dial","coast")]
        for profile,count in profiles:
            with self.subTest(profile=profile):
                theme=dict(motion="refined",sample_profile=profile)
                if profile.startswith("annual/"):
                    theme["edition_motion"]="annual"
                if "/" not in profile:
                    theme["edition_motion"]=profile
                slides=[dict(slide_number=i,html="<h2>测试</h2>") for i in range(1,count+1)]
                out=self.root/"sample.html"
                quick.deck_shell.compose_deck_file(slides,out,theme=theme,title="样稿")
                frames=re.findall(r'<section [^>]+>',out.read_text("utf8"))
                self.assertEqual(len(frames),count)
                for i,frame in enumerate(frames,1):
                    attrs=dict(re.findall(r'data-([\w-]+)="([^"]+)"',frame))
                    xml=sample_transition_xml(profile,i)
                    tr=ET.fromstring(f'<root xmlns:p="urn:pres">{xml}</root>')[0]
                    ms=tr.get("{http://schemas.microsoft.com/office/powerpoint/2010/main}dur")
                    self.assertEqual(attrs["transition-dur"],ms)
                    self.assertEqual(attrs["sample-effect"],tr[0].get("dir","fade"))
                    self.assertLessEqual(int(ms),345)
                    self.assertEqual(int(attrs.get("entry-lead",0)),edition_lead(profile,i))

    def test_photography_text_does_not_wait_for_an_absent_photo(self):
        from _edition_timing import _cues
        tree=ET.fromstring('<root><sp><cNvPr id="3" name="TextBox 1"/>'
                           '<off x="0" y="1000"/></sp></root>')
        self.assertEqual(next(_cues(tree,"coast",3))[0],20)
        self.assertEqual(next(_cues(tree,"coast",1))[0],490)

    def test_first_entrances_overlap_the_page_switch(self):
        from _cdp_dom import CdpBrowserSession
        from _runtime_utils import find_browser
        if not find_browser():
            self.skipTest("requires Chromium")
        material=(ROOT/"assets/annual/review.md").read_text("utf8")
        plan=route("",material,motion="标准",theme="keynote")
        pages,_=paginate("",material,plan)
        plan['pages']=pages
        theme=quick.design("keynote",plan["motion"])
        quick.apply_brand(theme,{})
        theme["independent_transitions"]=True
        slides=[]
        for i,page in enumerate(pages,1):
            plan["transition"]="推入" if i%2 else "淡入淡出"
            slides.append(quick.slide(page,i,len(pages),plan,"keynote",theme))
        out=self.root/"continuous.html"
        quick.deck_shell.compose_deck_file(slides,out,theme=theme,title="播放节奏")
        with CdpBrowserSession(1280,720,offline=True) as browser:
            browser.ws.call("Emulation.setEmulatedMedia",{
                "media":"screen","features":[{"name":"prefers-reduced-motion","value":"no-preference"}]})
            browser.goto_slide(out.as_uri(),1)
            results=browser.evaluate_json("""(() => {
                const result=[];
                document.body.classList.remove("capture-mode");
                for(let n=2;n<=deckApi.count();n++){
                    deckApi.goTo(n);
                    const active=document.querySelector(".slide.is-active");
                    const effects=active.getAnimations({subtree:true}).map(a=>a.effect);
                    const move=effects.find(e=>e.target===active);
                    const entries=effects.filter(e=>e.target!==active && e.target.dataset.anim);
                    const offsets=entries.map(e=>e.getTiming().delay-Number(e.target.dataset.animDelay||0));
                    result.push([active.dataset.transition,move?.getTiming().duration,
                                 entries.length, Math.min(...offsets),Math.max(...offsets)]);
                }
                deckApi.settle();
                return result;
            })()""")
        self.assertEqual(len(results),len(pages)-1)
        for kind,duration,count,first,last in results:
            self.assertGreater(count,0)
            self.assertEqual((first,last),(0,0))
            self.assertLessEqual(duration,210 if kind=="fade" else 320)

    def test_html_and_office_four_modes(self):
        content="# 实验\n## 区域\n|地区|订单|\n|---|---|\n|上海|10|\n|深圳|19|"
        compiler=quick.compile_html_to_pptx
        with patch.object(quick,"compile_html_to_pptx",side_effect=lambda *a,**kw: compiler(*a,**kw,no_browser=True)):
            for t,m in (("无","无"),("无","增强"),("推入","无"),("淡入淡出","轻量")):
                with self.subTest(transition=t,motion=m):
                    p=route("",transition=t,motion=m)
                    p["pages"],_=paginate("",content,p)
                    out=self.root/(t+m)
                    quick.build(out,"consult",p)
                    html=(out/"index.html").read_text("utf8")
                    self.assertIn('data-independent-transitions="true"',html)
                    attrs=re.findall(r'<section [^>]*data-transition="([^"]+)"(?: data-transition-dur="(\d+)")?',html)
                    self.assertEqual(len(attrs),len(p["pages"]))
                    self.assertEqual('data-reading-group="' in html,m!="无")
                    with ZipFile(out/"slides.pptx") as pkg:
                        for i,(kind,ms) in enumerate(attrs,1):
                            self.assertEqual(kind,{"推入":"push","无":"none","淡入淡出":"fade"}[t])
                            slide=ET.fromstring(pkg.read(f"ppt/slides/slide{i}.xml"))
                            self.assertEqual(len(slide.findall("{*}timing")),int(m!="无"))
                            transitions=slide.findall("{*}transition")
                            self.assertEqual(len(transitions),int(t!="无"))
                            if transitions:
                                self.assertIsNotNone(transitions[0].find("{*}"+kind))
                                self.assertEqual(transitions[0].get("{http://schemas.microsoft.com/office/powerpoint/2010/main}dur"),ms)
