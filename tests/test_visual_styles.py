import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import _cdp_dom
import deck_shell
import html_to_pptx
import lint_deck
import preview_styles
import verify_deck


class VisualStyleTest(unittest.TestCase):
    def test_style_assets_follow_roles_and_survive_native_export(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / 'index.html'
            target = root / 'deck.pptx'
            slides = [{'html': '<h1>Controlled workspace</h1>'},
                      {'visual_role': 'diagram', 'html': '<h2>Connection path</h2>'},
                      {'html': '<h2>Permission boundary</h2>'}]
            deck_shell.compose_deck_file(slides, source, theme={'visual_style': 'ice-fog'})
            plates = list(root.glob('media/otto-styles/ice-fog/*.png'))
            self.assertEqual({p.name for p in plates}, {'cover.png', 'diagram.png', 'reading.png'})
            self.assertEqual(len({p.read_bytes() for p in plates}), 3)
            self.assertNotIn('bg_image', slides[0])
            self.assertTrue(html_to_pptx.compile_html_to_pptx(source, target, no_browser=True)['ok'])
            with zipfile.ZipFile(target) as zf:
                self.assertEqual(len([n for n in zf.namelist() if n.startswith('ppt/media/')]), 3)
            report = verify_deck.verify_deliverables(source, pptx_path=target, skip_render=True)
            self.assertTrue(report['verification_ok'], report['issues'])

    def test_all_eight_presets_can_assemble_and_do_not_replace_custom_backgrounds(self):
        names = 'ice-fog mint-glass deep-aurora titanium amber cobalt orchid rose'.split()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name in names:
                with self.subTest(name=name):
                    source = root / name / 'index.html'
                    deck_shell.compose_deck_file([
                        {'bg_image': '', 'html': '<h1>Plain cover</h1>'},
                        {'visual_role': 'diagram', 'html': '<h2>Flow</h2>'},
                        {'bg_image': 'my-background.png', 'html': '<h3>Custom page</h3>'},
                    ], source, theme={'visual_style': name})
                    assets = source.parent / f'media/otto-styles/{name}'
                    self.assertEqual([p.name for p in assets.iterdir()], ['diagram.png'])
                    self.assertIn('my-background.png', source.read_text(encoding='utf-8'))
            changed = root / 'ice-fog/media/otto-styles/ice-fog/diagram.png'
            changed.write_bytes(b'user asset')
            with self.assertRaisesRegex(ValueError, 'conflicts with an existing file'):
                deck_shell.compose_deck_file([{'visual_role': 'diagram', 'html': '<h1>Test</h1>'}],
                                             root / 'ice-fog/other.html', theme={'visual_style': 'ice-fog'})
            self.assertEqual(changed.read_bytes(), b'user asset')

    def test_unknown_preset_role_and_unsupported_aspect_fail_before_writes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for style, role, ratio, error in [('invalid', 'cover', '16:9', 'Unknown visual_style'),
                                               ('ice-fog', 'typo', '16:9', 'Invalid visual_role'),
                                               ('ice-fog', 'cover', '3:4', '16:9')]:
                with self.subTest(style=style, role=role, ratio=ratio):
                    with self.assertRaisesRegex(ValueError, error):
                        deck_shell.compose_deck_file([{'visual_role': role, 'html': '<h1>Test</h1>'}], root / 'index.html',
                                                     theme={'visual_style': style}, ratio=ratio)
                    self.assertEqual(list(root.iterdir()), [])

    def test_slice1_optical_craft_layouts_compile_cleanly_in_static_and_dom_modes(self):
        layouts_dir = Path(__file__).resolve().parents[1] / 'assets' / 'visual-styles' / 'layouts'
        slide_files = sorted(layouts_dir.glob('s0[1-3]-*.html'))
        self.assertEqual(len(slide_files), 3)
        slides = [
            deck_shell.parse_slide_fragment_html(f.read_text(encoding='utf-8'), default_slide_number=i, source_name=f.name)
            for i, f in enumerate(slide_files, start=1)
        ]

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for style_name, expected_accent in (('cobalt', 'A5DEFF'), ('ice-fog', '06569B')):
                with self.subTest(style=style_name):
                    deck_html = root / style_name / 'index.html'
                    deck_shell.compose_deck_file(slides, deck_html, theme={'visual_style': style_name}, lang='zh-CN')
                    lint_rep = lint_deck.lint_deck_file(deck_html, offline=True, strict_svg=True)
                    self.assertEqual(lint_rep['status'], 'OK', lint_rep['errors'])
                    self.assertEqual(lint_rep['warnings'], [])

                    static_pptx = root / style_name / 'static.pptx'
                    st_rep = html_to_pptx.compile_html_to_pptx(deck_html, static_pptx, no_browser=True, do_audit=True)
                    self.assertTrue(st_rep['ok'], st_rep.get('audit'))
                    with zipfile.ZipFile(static_pptx) as zf:
                        s1_xml = zf.read('ppt/slides/slide1.xml').decode('utf-8')
                        s2_xml = zf.read('ppt/slides/slide2.xml').decode('utf-8')
                    self.assertIn(f'<a:srgbClr val="{expected_accent}"/>', s1_xml)
                    self.assertIn('在本机做事。', s1_xml)
                    self.assertGreaterEqual(s2_xml.count('<p:sp>'), 10)
                    v_static = verify_deck.verify_deliverables(deck_html, pptx_path=static_pptx, skip_render=True)
                    self.assertTrue(v_static['verification_ok'], v_static['issues'])

                    if html_to_pptx.ru.find_browser():
                        dom_pptx = root / style_name / 'dom.pptx'
                        dom_rep = html_to_pptx.compile_html_to_pptx(deck_html, dom_pptx, no_browser=False, do_audit=True)
                        self.assertTrue(dom_rep['ok'], dom_rep.get('audit'))
                        self.assertIn(dom_rep['mode'], ('dom-playwright', 'dom-cdp'))
                        with zipfile.ZipFile(dom_pptx) as zf:
                            ds1_xml = zf.read('ppt/slides/slide1.xml').decode('utf-8')
                        self.assertIn(f'<a:srgbClr val="{expected_accent}"/>', ds1_xml)
                        v_dom = verify_deck.verify_deliverables(deck_html, pptx_path=dom_pptx, skip_render=True)
                        self.assertTrue(v_dom['verification_ok'], v_dom['issues'])

    def test_slice2_all_eight_styles_across_five_layouts_and_signal_pulse_freeze(self):
        layouts_dir = Path(__file__).resolve().parents[1] / 'assets' / 'visual-styles' / 'layouts'
        slide_files = sorted(layouts_dir.glob('s0[1-5]-*.html'))
        self.assertEqual(
            [f.name for f in slide_files],
            [
                's01-signal-cover.html',
                's02-icon-flow.html',
                's03-evidence-thesis.html',
                's04-spatial-stack.html',
                's05-light-seam-compare.html',
            ],
        )
        slides = [
            deck_shell.parse_slide_fragment_html(f.read_text(encoding='utf-8'), default_slide_number=i, source_name=f.name)
            for i, f in enumerate(slide_files, start=1)
        ]
        presets = 'ice-fog mint-glass deep-aurora titanium amber cobalt orchid rose'.split()

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name in presets:
                with self.subTest(preset=name):
                    deck_html = root / name / 'index.html'
                    deck_shell.compose_deck_file(
                        slides,
                        deck_html,
                        theme={'visual_style': name, 'motion': 'refined'},
                        lang='zh-CN',
                    )
                    lint_rep = lint_deck.lint_deck_file(deck_html, offline=True, strict_svg=True)
                    self.assertEqual(lint_rep['status'], 'OK', lint_rep['errors'])
                    self.assertEqual(lint_rep['warnings'], [])

                    static_pptx = root / name / 'static-5.pptx'
                    st_rep = html_to_pptx.compile_html_to_pptx(deck_html, static_pptx, no_browser=True, do_audit=True)
                    self.assertTrue(st_rep['ok'], st_rep.get('audit'))
                    with zipfile.ZipFile(static_pptx) as zf:
                        s4_xml = zf.read('ppt/slides/slide4.xml').decode('utf-8')
                    self.assertGreaterEqual(s4_xml.count('SVG polygon '), 9)
                    v_static = verify_deck.verify_deliverables(deck_html, pptx_path=static_pptx, skip_render=True)
                    self.assertTrue(v_static['verification_ok'], v_static['issues'])

            if html_to_pptx.ru.find_browser():
                for dom_style in ('cobalt', 'ice-fog'):
                    with self.subTest(dom_preset=dom_style):
                        src_html = root / dom_style / 'index.html'
                        dom_pptx = root / dom_style / 'dom-5.pptx'
                        dom_rep = html_to_pptx.compile_html_to_pptx(
                            src_html, dom_pptx, no_browser=False, do_audit=True, text_grouping='block',
                        )
                        self.assertTrue(dom_rep['ok'], dom_rep.get('audit'))
                        v_dom = verify_deck.verify_deliverables(src_html, pptx_path=dom_pptx, skip_render=True)
                        self.assertTrue(v_dom['verification_ok'], v_dom['issues'])

                # Verify block-grouping + --expand-click-steps on s02 (3 progressive frames) & s04 (4 L1->L3 spotlight frames)
                mint_html = root / 'mint-glass' / 'index.html'
                steps_pptx = root / 'mint-glass' / 'dom-steps.pptx'
                steps_rep = html_to_pptx.compile_html_to_pptx(
                    mint_html, steps_pptx, no_browser=False, do_audit=True,
                    text_grouping='block', expand_click_steps=True,
                )
                self.assertTrue(steps_rep['ok'], steps_rep.get('audit'))
                self.assertEqual(steps_rep['slide_count'], 10)
                self.assertEqual(steps_rep['step_expansion']['slide_map']['2'], [2, 3, 4])
                self.assertEqual(steps_rep['step_expansion']['slide_map']['4'], [6, 7, 8, 9])
                v_steps = verify_deck.verify_deliverables(mint_html, pptx_path=steps_pptx, skip_render=True)
                self.assertTrue(v_steps['verification_ok'], v_steps['issues'])
                self.assertEqual(v_steps['pptx_text_parity']['premature'], [])
                self.assertEqual(v_steps['pptx_text_parity']['missing'], [])

                # Verify [data-signal-pulse] activates ONLY in interactive refined mode and freezes in ?slide=N & @media print
                pulse_url = (root / 'cobalt' / 'index.html').resolve().as_uri()
                probe_js = """(() => {
                    const el = document.querySelector('.slide.is-active [data-signal-pulse]');
                    if (!el) return null;
                    const cs = getComputedStyle(el);
                    return {
                        capture: document.body.classList.contains('capture-mode'),
                        anim: cs.animationName,
                        dash: cs.strokeDasharray,
                    };
                })()"""
                with _cdp_dom.CdpBrowserSession(1920, 1080, offline=True) as sess:
                    assert sess.ws is not None
                    # 1. ?slide=1 capture-mode -> deterministically static solid line even when motion preference is unrestricted
                    sess.ws.call(
                        'Emulation.setEmulatedMedia',
                        {'media': 'screen', 'features': [{'name': 'prefers-reduced-motion', 'value': 'no-preference'}]},
                    )
                    sess.goto_slide(pulse_url, 1)
                    cap_state = sess.evaluate_json(probe_js)
                    self.assertIsInstance(cap_state, dict)
                    self.assertTrue(cap_state['capture'])
                    self.assertEqual(cap_state['anim'], 'none')
                    self.assertEqual(cap_state['dash'], 'none')

                    # 2. Interactive refined view -> pulse active
                    sess.ws.call('Page.navigate', {'url': pulse_url})
                    deadline = time.monotonic() + 8.0
                    live_state = None
                    while time.monotonic() < deadline:
                        if sess.evaluate_json("document.readyState === 'complete'"):
                            live_state = sess.evaluate_json(probe_js)
                            if isinstance(live_state, dict):
                                break
                        time.sleep(0.05)
                    self.assertIsInstance(live_state, dict)
                    self.assertFalse(live_state['capture'])
                    self.assertEqual(live_state['anim'], 'otto-signal-pulse')
                    self.assertNotEqual(live_state['dash'], 'none')

                    # 3. @media print -> deterministically static solid line
                    sess.ws.call(
                        'Emulation.setEmulatedMedia',
                        {'media': 'print', 'features': [{'name': 'prefers-reduced-motion', 'value': 'no-preference'}]},
                    )
                    print_state = sess.evaluate_json(probe_js)
                    self.assertEqual(print_state['anim'], 'none')
                    self.assertEqual(print_state['dash'], 'none')

    def test_slice3_visual_styles_preview_board_and_stage_presenter_lightbox(self):
        repo_root = Path(__file__).resolve().parents[1]
        preview_cli = repo_root / 'scripts' / 'preview_styles.py'
        self.assertLess(len(preview_cli.read_text(encoding='utf-8').splitlines()), 500)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            board_html = root / 'preview' / 'visual-styles.html'

            # 1. Invalid combinations fail before creating output files
            bad_ratio = subprocess.run(
                [sys.executable, '-B', str(preview_cli), '--visual-styles', '--ratio', '3:4', '--out', str(board_html)],
                capture_output=True, encoding='utf-8',
            )
            self.assertEqual(bad_ratio.returncode, 2)
            self.assertFalse(board_html.exists())

            sample_story = repo_root / 'assets' / 'previews' / 'global-ev-sales.zh-CN.json'
            bad_combo = subprocess.run(
                [sys.executable, '-B', str(preview_cli), '--visual-styles', '--story', str(sample_story), '--out', str(board_html)],
                capture_output=True, encoding='utf-8',
            )
            self.assertEqual(bad_combo.returncode, 2)
            self.assertFalse(board_html.exists())

            # 2. Generate 9x3 visual-styles preview board & pass offline strict-svg lint
            res = preview_styles.generate_style_preview(
                board_html, title='云端到本机工作区', visual_styles=True,
            )
            self.assertTrue(res['ok'])
            self.assertEqual(res['mode'], 'visual-styles')
            self.assertEqual(
                [opt['id'] for opt in res['options']],
                'ice-fog mint-glass deep-aurora titanium amber cobalt orchid rose aurora-silk'.split(),
            )
            self.assertEqual(res['roles'], ['cover', 'diagram', 'reading'])
            self.assertEqual(len(list((root / 'preview' / 'media' / 'otto-styles').rglob('*.png'))), 27)
            self.assertTrue(board_html.with_suffix('.json').is_file())

            lint_board = lint_deck.lint_deck_file(board_html, offline=True, strict_svg=True, check_contrast=False)
            self.assertEqual(lint_board['status'], 'OK', lint_board['errors'])
            self.assertEqual(lint_board['warnings'], [])

            # Attribute-only ID namespacing must never corrupt visible copy or data-icon values matching an ID
            ns_sample = preview_styles.vsp._namespace_fragment_ids(
                '<div id="cloud" aria-describedby="cloud"><svg data-icon="cloud"></svg><p>cloud flow</p></div>',
                'vsp-test',
            )
            self.assertIn('id="vsp-test-cloud"', ns_sample)
            self.assertIn('aria-describedby="vsp-test-cloud"', ns_sample)
            self.assertIn('data-icon="cloud"', ns_sample)
            self.assertIn('<p>cloud flow</p>', ns_sample)

            # 3. Assemble 5-slide deck and test Lightbox, Blackout, Presenter Console & ?slide=N isolation via CDP
            if not html_to_pptx.ru.find_browser():
                return

            layouts_dir = repo_root / 'assets' / 'visual-styles' / 'layouts'
            slide_files = sorted(layouts_dir.glob('s0[1-5]-*.html'))
            slides = [
                deck_shell.parse_slide_fragment_html(f.read_text(encoding='utf-8'), default_slide_number=i, source_name=f.name)
                for i, f in enumerate(slide_files, start=1)
            ]
            # Full-slide default diagrams no longer ship data-lightbox; opt-in on slide 4 explicitly to test Z / Alt+Click contract
            self.assertNotIn('data-lightbox', slides[3]['html'])
            slides[3]['html'] = slides[3]['html'].replace('<svg class="vs-spatial"', '<svg class="vs-spatial" data-lightbox="true"', 1)
            deck_html = root / 'stage' / 'index.html'
            deck_shell.compose_deck_file(slides, deck_html, theme={'visual_style': 'cobalt'}, lang='zh-CN')
            deck_url = deck_html.resolve().as_uri()

            with _cdp_dom.CdpBrowserSession(1920, 1080, offline=True) as sess:
                assert sess.ws is not None
                # 3a. ?slide=4 capture-mode must ignore P, B, Z, and Alt+Click [data-lightbox] completely
                sess.goto_slide(deck_url, 4)
                cap_probe = sess.evaluate_json("""(() => {
                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'p', bubbles: true }));
                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'b', bubbles: true }));
                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', bubbles: true }));
                    const lb = document.querySelector('.slide.is-active [data-lightbox]');
                    if (lb) lb.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, altKey: true }));
                    return {
                        capture: document.body.classList.contains('capture-mode'),
                        slide: window.deckApi.current(),
                        lightbox: window.deckApi.isLightboxOpen(),
                        blackout: window.deckApi.isBlackout(),
                        presenterDisplay: getComputedStyle(document.getElementById('deck-presenter')).display,
                    };
                })()""")
                self.assertTrue(cap_probe['capture'])
                self.assertEqual(cap_probe['slide'], 4)
                self.assertFalse(cap_probe['lightbox'])
                self.assertFalse(cap_probe['blackout'])
                self.assertEqual(cap_probe['presenterDisplay'], 'none')

                # 3b. Interactive mode: plain click advances slide (never pops lightbox); Alt+Click & Z open lightbox with isolated IDs; Esc/Z close; P opens ?presenter=1; B toggles blackout
                sess.ws.call('Page.navigate', {'url': deck_url})
                deadline = time.monotonic() + 8.0
                while time.monotonic() < deadline:
                    if sess.evaluate_json("document.readyState === 'complete' && Boolean(window.deckApi)"):
                        break
                    time.sleep(0.05)

                live_probe = sess.evaluate_json("""(() => {
                    window.deckApi.goTo(4, { instant: true });
                    const lbTarget = document.querySelector('.slide.is-active [data-lightbox]');
                    lbTarget.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: 1200 }));
                    const openAfterPlainClick = window.deckApi.isLightboxOpen();
                    const slideAfterPlainClick = window.deckApi.current();

                    window.deckApi.goTo(4, { instant: true });
                    const lbTarget2 = document.querySelector('.slide.is-active [data-lightbox]');
                    lbTarget2.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: 1200, altKey: true }));
                    const openAfterAltClick = window.deckApi.isLightboxOpen();
                    const slideDuringLb = window.deckApi.current();
                    const allIds = Array.from(document.querySelectorAll('[id]')).map(n => n.id).filter(Boolean);
                    const dupCount = allIds.length - new Set(allIds).size;

                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
                    const closedAfterEsc = !window.deckApi.isLightboxOpen();
                    const slideAfterEsc = window.deckApi.current();

                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', bubbles: true, cancelable: true }));
                    const openAfterZ = window.deckApi.isLightboxOpen();
                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', bubbles: true, cancelable: true }));
                    const closedAfterZ = !window.deckApi.isLightboxOpen();

                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'b', bubbles: true, cancelable: true }));
                    const blackoutOn = window.deckApi.isBlackout();
                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
                    const blackoutOff = !window.deckApi.isBlackout();

                    let openedUrl = '';
                    const origOpen = window.open;
                    window.open = (u) => { openedUrl = String(u || ''); return { closed: false, focus() {}, postMessage() {} }; };
                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'p', bubbles: true, cancelable: true }));
                    window.open = origOpen;

                    // Untrusted window.postMessage presenter-sync without opener/popup handle must be rejected
                    window.dispatchEvent(new MessageEvent('message', {
                        data: { type: 'otto-deck:presenter-sync', sender: 'spoofed-frame', index: 0, blackout: true },
                        source: window,
                    }));
                    const slideAfterSpoof = window.deckApi.current();
                    const blackoutAfterSpoof = window.deckApi.isBlackout();

                    return {
                        openAfterPlainClick,
                        slideAfterPlainClick,
                        openAfterAltClick,
                        slideDuringLb,
                        dupCount,
                        closedAfterEsc,
                        slideAfterEsc,
                        openAfterZ,
                        closedAfterZ,
                        blackoutOn,
                        blackoutOff,
                        openedUrl,
                        slideAfterSpoof,
                        blackoutAfterSpoof,
                    };
                })()""")
                self.assertFalse(live_probe['openAfterPlainClick'])
                self.assertEqual(live_probe['slideAfterPlainClick'], 5)
                self.assertTrue(live_probe['openAfterAltClick'])
                self.assertEqual(live_probe['slideDuringLb'], 4)
                self.assertEqual(live_probe['dupCount'], 0)
                self.assertTrue(live_probe['closedAfterEsc'])
                self.assertEqual(live_probe['slideAfterEsc'], 4)
                self.assertTrue(live_probe['openAfterZ'])
                self.assertTrue(live_probe['closedAfterZ'])
                self.assertTrue(live_probe['blackoutOn'])
                self.assertTrue(live_probe['blackoutOff'])
                self.assertIn('presenter=1', live_probe['openedUrl'])
                self.assertEqual(live_probe['slideAfterSpoof'], 4)
                self.assertFalse(live_probe['blackoutAfterSpoof'])

                # 3c. ?presenter=1 dual-window BroadcastChannel console syncs slide, next preview, notes & blackout
                sess.ws.call('Page.navigate', {'url': f'{deck_url}?presenter=1'})
                deadline = time.monotonic() + 8.0
                while time.monotonic() < deadline:
                    if sess.evaluate_json("document.readyState === 'complete' && Boolean(window.deckApi && window.deckApi.isPresenterMode())"):
                        break
                    time.sleep(0.05)

                pres_probe = sess.evaluate_json("""(async () => {
                    const ch = new BroadcastChannel(window.deckApi.channelName());
                    const received = [];
                    ch.onmessage = (ev) => received.push(ev.data);

                    const initNotes = document.getElementById('presenter-notes').textContent;
                    const initNext = document.getElementById('presenter-next-label').textContent;

                    // Simulate audience window advancing to slide 3 with blackout=true over BroadcastChannel
                    ch.postMessage({ type: 'otto-deck:presenter-sync', sender: 'peer-audience', index: 2, stepIndex: 0, blackout: true });
                    await new Promise((r) => setTimeout(r, 80));
                    const syncedSlide = window.deckApi.current();
                    const syncedBlackout = window.deckApi.isBlackout();
                    const nextLabelAt3 = document.getElementById('presenter-next-label').textContent;

                    // Presenter advances via Next button -> broadcasts back to peer-audience
                    document.getElementById('presenter-next').click();
                    await new Promise((r) => setTimeout(r, 80));
                    ch.close();

                    return {
                        presenterVisible: getComputedStyle(document.getElementById('deck-presenter')).display === 'grid',
                        initNotes,
                        initNext,
                        syncedSlide,
                        syncedBlackout,
                        nextLabelAt3,
                        afterNextSlide: window.deckApi.current(),
                        peerBroadcastIndices: received.filter(m => m && m.type === 'otto-deck:presenter-sync').map(m => m.index),
                    };
                })()""")
                self.assertTrue(pres_probe['presenterVisible'])
                self.assertIn('封面图是信号路径示意', pres_probe['initNotes'])
                self.assertIn('Slide 2/5', pres_probe['initNext'])
                self.assertEqual(pres_probe['syncedSlide'], 3)
                self.assertTrue(pres_probe['syncedBlackout'])
                self.assertIn('Slide 4/5', pres_probe['nextLabelAt3'])
                self.assertEqual(pres_probe['afterNextSlide'], 4)
                self.assertIn(3, pres_probe['peerBroadcastIndices'])
