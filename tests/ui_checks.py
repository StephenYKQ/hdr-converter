"""Widget-level regression tests; run in a GUI-capable macOS session."""
import json
from pathlib import Path
import sys
import types
import time
import tempfile
from PIL import Image
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from gui import App, DEFAULTS

app=App()
app.update()
results=[]

def check(label,condition):
    if not condition:
        raise AssertionError(label)
    results.append(label)

try:
    check('Main window title bar has no product name', app.title() == '')
    check('Default window matches minimum size', (app.winfo_width(), app.winfo_height()) == app.minsize() == (920, 960))
    check('Default location is blank and uses each input directory', app._out_var.get() == '' and app._output_directory() is None)
    buttons = app._file_buttons
    check('File actions are ordered without overlap', all(
        a.winfo_rootx() + a.winfo_width() + 8 == b.winfo_rootx()
        for a, b in zip(buttons, buttons[1:])))
    check('File actions are below the table with spacing',
          buttons[0].winfo_rooty() >= app._file_table.winfo_rooty() + app._file_table.winfo_height() + 16)
    check('Buttons and location field have equal heights',
          len({w.winfo_height() for w in [*buttons, app._location_entry, app._convert_btn]}) == 1)
    app._out_var.set('')
    check('Empty location also uses each input directory', app._output_directory() is None)
    app._out_var.set('/private/tmp')
    check('Explicit output directory is respected', app._output_directory() == Path('/private/tmp'))
    app._out_var.set('Input Location')
    check('Original ACES wording restored', app._gamut.get() == 'Compress (ACES RGC)')
    check('PQ included in color-space option', app._primaries.get() == 'P3-D65 ST2084')
    check('No preview widgets or workers', not hasattr(app,'_canvas') and not hasattr(app,'_preview_pool'))
    settings=app._collect_settings()
    check('Input defaults to P3-D65/PQ',settings.input_color_space=='p3' and settings.transfer=='pq')
    app._primaries.set('BT.2020 ST2084')
    check('BT.2020 keeps PQ',app._collect_settings().input_color_space=='bt2020' and app._collect_settings().transfer=='pq')
    check('JPEG options visible',app._jpeg_options.winfo_ismapped() and not app._hevc_options.winfo_ismapped())
    app._kind.set('Adaptive HDR HEIC'); app.update()
    check('Adaptive HDR uses its compact display name and shared RGB controls',
          app._kind.get() == 'Adaptive HDR HEIC' and app._jpeg_options.winfo_ismapped() and not app._hevc_options.winfo_ismapped())
    app._kind.set('Apple Gain Map HEIC'); app.update()
    check('Apple Gain Map uses its compact display name',
          app._kind.get() == 'Apple Gain Map HEIC' and app._legacy_options.winfo_ismapped() and not app._jpeg_options.winfo_ismapped())
    app._gm_gamma.set('invalid hidden gamma'); app._bw.set(True); app._rgb_gain.set(True)
    legacy_settings = app._collect_settings()
    check('Legacy ignores hidden RGB and Gamma options', not legacy_settings.bw_sdr and not legacy_settings.force_rgb_gainmap and legacy_settings.gainmap_gamma == 1.)
    app._gm_gamma.set('1.0'); app._bw.set(False); app._rgb_gain.set(False)
    for key,default in DEFAULTS.items():
        entry=app._grade_entries[key]
        check(f'{key}: wheel handler runs before Entry',entry.bindtags()[0]=='PrimariesWheel')
        app._reset_one(key)
        # Tests the native binding with real Tk event dispatch, no focus required.
        entry.event_generate('<MouseWheel>',delta=1)
        app.update()
        step=1 if key=='offset' else .01
        check(f'{key}: wheel up +{step}',float(app._grade[key].get())==round(default+step,2))
        entry.event_generate('<MouseWheel>',delta=-1)
        app.update()
        check(f'{key}: wheel down -{step}',float(app._grade[key].get())==default)
        entry.event_generate('<MouseWheel>',delta=120)
        app.update()
        check(f'{key}: 120 delta is one detent',float(app._grade[key].get())==round(default+step,2))
        app._reset_one(key)
        check(f'{key}: independent reset',float(app._grade[key].get())==default)
        app._begin_drag(types.SimpleNamespace(x_root=100),key)
        app._drag_grade(types.SimpleNamespace(x_root=104),key)
        check(f'{key}: strip drag',float(app._grade[key].get())==round(default+step,2))
        app._reset_one(key)
    app._kind.set('Single-frame MP4'); app.update()
    check('HEVC hides all JPEG controls',app._hevc_options.winfo_ismapped() and not app._jpeg_options.winfo_ismapped())
    check('Automatic quality visible',app._hevc_auto.winfo_ismapped() and not app._hevc_restrict.winfo_ismapped())
    app._quality.set('bad hidden JPEG text')
    check('Hidden JPEG text does not block HEVC',app._collect_settings().hevc_rate_control=='automatic')
    app._hevc_mode.set('Restrict to'); app._bitrate.set('25000'); app.update()
    check('Restrict to shows Kb/s',not app._hevc_auto.winfo_ismapped() and app._hevc_restrict.winfo_ismapped())
    check('Bitrate reaches exporter settings',app._collect_settings().bitrate_kbps==25000)
    check('HEVC defaults to matching input primaries and full range',
          app._collect_settings().hevc_color_space == 'match' and app._collect_settings().hevc_data_levels == 'full')
    app._hevc_space.set('BT.2020'); app._hevc_profile.set('Main10 4:2:2'); app._hevc_levels.set('Video')
    hevc_settings = app._collect_settings()
    check('HEVC exposes BT.2020, Main10 4:2:2, and Video-range options',
          hevc_settings.hevc_color_space == 'bt2020' and hevc_settings.hevc_profile == 'main422-10'
          and hevc_settings.hevc_data_levels == 'video')
    app._kind.set('Ultra HDR JPEG'); app._quality.set('95'); app._bitrate.set('bad hidden HEVC text'); app.update()
    check('Hidden HEVC text does not block JPEG',app._collect_settings().quality==95)
    app._width.set('bad hidden dimensions')
    check('Original resolution ignores disabled edits',app._collect_settings().width==0)
    app._resize.set(True); app._width.set('1920'); app._height.set('1080'); app._update_resize(); app.update()
    check('Locked resize only accepts width and computes height',
          app._collect_settings().width==1920 and app._collect_settings().height==0
          and app._height_entry.instate(['disabled']) and app._size_fields.winfo_ismapped())
    app._resize_axis.set('Height'); app._height.set('50%'); app._update_resize()
    check('Locked resize supports percentages on the selected dimension',
          app._collect_settings().width==0 and app._collect_settings().height=='50%'
          and app._width_entry.instate(['disabled']))
    app._aspect.set(False); app._update_resize()
    app._width.set('1920'); app._height.set('1080')
    check('Unlocked resize accepts independent dimensions',
          app._collect_settings().width==1920 and app._collect_settings().height==1080)
    with tempfile.TemporaryDirectory() as directory:
        image_path = (Path(directory) / 'metadata-test.png').resolve()
        Image.new('RGB', (640, 360)).save(image_path)
        with patch('image_io.decode_image', side_effect=AssertionError('Unexpected pixel decode')):
            app._append_paths([image_path])
            deadline = time.monotonic() + 5
            while app._file_table.item(str(image_path), 'values')[1] == '—' and time.monotonic() < deadline:
                app.update()
                time.sleep(.02)
            values = app._file_table.item(str(image_path), 'values')
            check('File table reports resolution from headers', values[1] == '640 × 360')
            check('File table reports disk file size', values[2] == app._format_size(image_path.stat().st_size))
        check('File table has three labeled columns', app._file_table['columns'] == ('name', 'resolution', 'size'))
        app._file_table.selection_set(str(image_path))
        app._remove_selected()
        check('Table selection removes corresponding source', not app._files and not app._file_table.get_children())
    style = __import__('tkinter').ttk.Style(app)
    indicator = style.layout('TCheckbutton')[0][1]['children'][0][0]
    check('Checkbox uses spaced custom indicator', indicator == 'Converter.check')
    strings=[]
    def visit(widget):
        try: strings.append(str(widget.cget('text')))
        except Exception: pass
        for child in widget.winfo_children(): visit(child)
    visit(app)
    check('No old branding remains in visible app labels', not any('Studio' in value for value in strings))
    check('All app labels in English',not any('\u4e00' <= c <= '\u9fff' for c in ''.join(strings)))
    app._kind.set('Ultra HDR JPEG'); app.update()
    check('All JPEG controls remain visible without an Advanced button',
          app._jpeg_options.winfo_ismapped() and not hasattr(app, '_advanced_button'))
    app._kind.set('Single-frame MP4'); app.update()
    check('Format switches preserve the shared settings layout height',
          app._format_options.winfo_height() >= app._jpeg_options.winfo_reqheight()
          and app._format_options.winfo_height() >= app._hevc_options.winfo_reqheight())
    app._resize.set(False); app._update_resize(); app.update()
    start = time.monotonic()
    app._resize_button.focus_set(); app._resize_button.event_generate('<space>'); app.update()
    check('Keyboard button activation responds without the Tcl delay',
          app._resize.get() and time.monotonic() - start < .1)
    check('No stock separator bevels', all('TSeparator' != w.winfo_class() for w in app.winfo_children()))
    # Capture geometry for layout verification without a screen capture API.
    state={'checks':results,'window':[app.winfo_width(),app.winfo_height()],
           'labels':strings,'primaries':{k:[v[0].winfo_rootx(),v[0].winfo_rooty(),v[0].winfo_width(),v[0].winfo_height()] for k,v in app._grade_zones.items()}}
    Path('artifacts/ui-checks.json').write_text(json.dumps(state,indent=2))
    print(f'PASS: {len(results)} UI checks')
finally:
    app._close()
