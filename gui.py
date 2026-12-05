"""HDR Converter: PQ still-image grading and export."""
from __future__ import annotations
import queue
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageDraw, ImageTk
from grading import Primaries
from image_io import DecodeCache, SUPPORTED_EXTENSIONS, inspect_image
from processing import Settings, parse_dimension
from exporter import export_image
from apple_gainmap import apple_gainmap_available as _apple_gainmap_available
try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    Base = TkinterDnD.Tk
except ImportError:
    Base = tk.Tk
    DND_FILES = None

BG = '#161616'
FIELD = '#262626'
TEXT = '#f4f4f4'
MUTED = '#a8a8a8'
LINE = '#303030'
ACCENT = '#0f62fe'
DEFAULTS = {'lift': 0., 'gamma': 0., 'gain': 1., 'offset': 25.}
LIMITS = {'lift': (-1., 1.), 'gamma': (-1., 1.), 'gain': (0., 10.), 'offset': (-100., 100.)}
OUTPUT_FORMATS = {'Ultra HDR JPEG': 'uhdr', 'Adaptive HDR HEIC': 'apple_gainmap',
                  'Apple Gain Map HEIC': 'apple_gainmap_legacy', 'Single-frame MP4': 'hevc'}


class App(Base):
    def __init__(self):
        super().__init__()
        self.title('')
        self.geometry('920x960')
        self.minsize(920, 960)
        self.configure(bg=BG)
        self._files = []
        self._cache = DecodeCache()
        self._queue = queue.Queue()
        self._metadata_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="metadata")
        self._cancel_event = threading.Event()
        self._exporting = False
        self._closing = False
        self._done = self._success = self._errors = 0
        self._logs = []
        self._wheel_targets = {}
        self._grade_zones = {}
        self._grade_entries = {}
        self._drag_start = None
        self._style()
        self._variables()
        self._build_ui()
        self._update_output_controls()
        self._kind.trace_add('write', lambda *_: self._update_output_controls())
        self._hevc_mode.trace_add('write', lambda *_: self._update_hevc_quality())
        # ttk's keyboard activation sleeps inside Tcl. Use asynchronous feedback
        # and a local bindtag so other Tk windows keep their default bindings.
        self.bind_class('ResponsiveButton', '<space>', self._activate_button)
        self.bind_class('ResponsiveButton', '<<Invoke>>', self._activate_button)
        self._responsive_buttons(self)
        # Tk/macOS may route wheel events to the focused widget. Resolve the
        # pointer target and dispatch before Entry/Canvas class bindings.
        self.bind_class('PrimariesWheel', '<MouseWheel>', self._dispatch_wheel)
        if self.tk.call('tk', 'windowingsystem') == 'x11':
            self.bind_class('PrimariesWheel', '<Button-4>', lambda e: self._dispatch_wheel(e, 1))
            self.bind_class('PrimariesWheel', '<Button-5>', lambda e: self._dispatch_wheel(e, -1))
        self.bind_all('<MouseWheel>', self._dispatch_wheel, add='+')
        self.after(50, self._poll)
        self.protocol('WM_DELETE_WINDOW', self._close)
        self.bind('<Command-o>', lambda _: self._add_files())

    def _style(self):
        s = ttk.Style(self)
        s.theme_use('clam')
        self._style_images = []

        def rounded(fill, outline=None, size=(24, 32), radius=9):
            scale = 4
            im = Image.new('RGBA', (size[0] * scale, size[1] * scale), BG)
            draw = ImageDraw.Draw(im)
            draw.rounded_rectangle((0, 0, im.width-1, im.height-1), radius * scale,
                                   fill=fill, outline=outline, width=scale)
            im = im.resize(size, Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(im, master=self)
            self._style_images.append(photo)
            return photo

        def icon(kind, selected=False):
            im = Image.new('RGBA', (24 if kind == 'check' else 18, 18),
                           BG if kind == 'check' else (0, 0, 0, 0))
            draw = ImageDraw.Draw(im)
            if kind == 'check':
                draw.rounded_rectangle((0, 1, 15, 16), 2,
                                       fill=ACCENT if selected else FIELD,
                                       outline=ACCENT if selected else '#a8a8a8')
                if selected:
                    draw.line((5, 9, 8, 12, 13, 6), fill='#ffffff', width=2)
            else:
                draw.polygon(((5, 7), (13, 7), (9, 11)), fill=MUTED)
            photo = ImageTk.PhotoImage(im, master=self)
            self._style_images.append(photo)
            return photo

        normal = rounded('#393939')
        hover = rounded('#4c4c4c')
        pressed = rounded('#525252')
        disabled = rounded('#262626')
        field = rounded(FIELD)
        focus = rounded(FIELD, '#4589ff')
        export = rounded(ACCENT)
        export_hover = rounded('#0353e9')
        s.element_create('Converter.button', 'image', normal,
                         ('disabled', disabled), ('pressed', pressed), ('active', hover),
                         border=9, sticky='nsew')
        s.element_create('Converter.export', 'image', export,
                         ('disabled', disabled), ('pressed', hover), ('active', export_hover),
                         border=9, sticky='nsew')
        s.element_create('Converter.field', 'image', field, ('focus', focus), border=9, sticky='nsew')
        s.element_create('Converter.downarrow', 'image', icon('arrow'), sticky='e')
        s.element_create('Converter.check', 'image', icon('check'),
                         ('selected', icon('check', True)), sticky='w')
        button_children = [('Button.padding', {'sticky': 'nsew', 'children': [
            ('Button.label', {'sticky': 'nsew'})]})]
        s.layout('TButton', [('Converter.button', {'sticky': 'nsew', 'children': button_children})])
        s.layout('Export.TButton', [('Converter.export', {'sticky': 'nsew', 'children': button_children})])
        s.layout('TEntry', [('Converter.field', {'sticky': 'nsew', 'children': [
            ('Entry.padding', {'sticky': 'nsew', 'children': [('Entry.textarea', {'sticky': 'nsew'})]})]})])
        s.layout('TCombobox', [('Converter.field', {'sticky': 'nsew', 'children': [
            ('Converter.downarrow', {'side': 'right', 'sticky': 'ns'}),
            ('Combobox.padding', {'sticky': 'nsew', 'children': [
                ('Combobox.textarea', {'sticky': 'nsew'})]})]})])
        s.layout('TCheckbutton', [('Checkbutton.padding', {'sticky': 'nsew', 'children': [
            ('Converter.check', {'side': 'left', 'sticky': 'w'}),
            ('Checkbutton.label', {'side': 'left', 'sticky': 'w'})]})])
        trough = rounded(FIELD, size=(8, 6), radius=3)
        progress = rounded(ACCENT, size=(8, 6), radius=3)
        s.element_create('Converter.trough', 'image', trough, border=2, sticky='nsew')
        s.element_create('Converter.pbar', 'image', progress, border=2, sticky='nsew')
        s.layout('Horizontal.TProgressbar', [('Converter.trough', {'sticky': 'nsew', 'children': [
            ('Converter.pbar', {'side': 'left', 'sticky': 'ns'})]})])
        # A slim dark thumb with no arrows or platform bevel.
        scroll_thumb = rounded('#525252', size=(8, 24), radius=4)
        s.element_create('Converter.thumb', 'image', scroll_thumb, border=4, sticky='ns')
        s.layout('Vertical.TScrollbar', [('Vertical.Scrollbar.trough', {'sticky': 'ns', 'children': [
            ('Converter.thumb', {'sticky': 'nswe'})]})])
        s.configure('.', background=BG, foreground=TEXT, font=('Helvetica Neue', 12), borderwidth=0)
        s.configure('TFrame', background=BG)
        s.configure('TLabel', background=BG, foreground=TEXT)
        s.configure('Muted.TLabel', foreground=MUTED)
        s.configure('Section.TLabel', foreground=MUTED, font=('Helvetica Neue', 10, 'bold'))
        s.configure('TButton', background=BG, foreground=TEXT, padding=(12, 0), width=9,
                    anchor='center', borderwidth=0)
        s.map('TButton', foreground=[('disabled', '#8d8d8d')])
        s.configure('Export.TButton', foreground='#ffffff', padding=(12, 0), width=9)
        s.map('Export.TButton', foreground=[('disabled', MUTED)])
        s.configure('TEntry', fieldbackground=FIELD, background=BG, foreground=TEXT,
                    insertcolor=TEXT, padding=(10, 0), borderwidth=0)
        s.map('TEntry', foreground=[('disabled', '#737373')])
        s.configure('TCombobox', fieldbackground=FIELD, background=BG, foreground=TEXT,
                    arrowcolor=MUTED, padding=(10, 0), borderwidth=0)
        s.map('TCombobox', fieldbackground=[('readonly', FIELD)], foreground=[('readonly', TEXT)],
              selectbackground=[('readonly', FIELD)], selectforeground=[('readonly', TEXT)])
        s.configure('TCheckbutton', background=BG, foreground=TEXT,
                    font=('Helvetica Neue', 12), padding=(0, 4), anchor='w')
        s.map('TCheckbutton', background=[('active', BG)])
        s.configure('Horizontal.TProgressbar', background=BG, thickness=4)
        s.configure('Vertical.TScrollbar', background=BG, troughcolor=BG, bordercolor=BG,
                    lightcolor=BG, darkcolor=BG, borderwidth=0, width=8, arrowsize=0)
        s.layout('Treeview', [('Treeview.treearea', {'sticky': 'nsew'})])
        s.configure('Treeview', background='#202020', fieldbackground='#202020', foreground=TEXT,
                    rowheight=36, font=('Helvetica Neue', 11), borderwidth=0, padding=0)
        s.map('Treeview', background=[('selected', '#0043ce')], foreground=[('selected', '#ffffff')])
        s.layout('Treeview.Heading', [('Treeheading.cell', {'sticky': 'nswe'}),
            ('Treeheading.padding', {'sticky': 'nswe', 'children': [
                ('Treeheading.text', {'sticky': 'we'})]})])
        s.configure('Treeview.Heading', background='#303030', foreground=TEXT,
                    font=('Helvetica Neue', 10, 'bold'), padding=(12, 9), relief='flat')
        s.map('Treeview.Heading', background=[('active', '#393939')])
        self.option_add('*TCombobox*Listbox.background', FIELD)
        self.option_add('*TCombobox*Listbox.foreground', TEXT)
        self.option_add('*TCombobox*Listbox.selectBackground', '#393939')

    def _separator(self, parent, vertical=False):
        # Solid 1px rules avoid the theme's raised white separator element.
        return tk.Frame(parent, background=LINE, borderwidth=0, highlightthickness=0,
                        width=1 if vertical else 0, height=0 if vertical else 1)

    def _variables(self):
        self._grade = {k: tk.StringVar(value=f'{v:.2f}') for k, v in DEFAULTS.items()}
        self._out_var = tk.StringVar(value='')
        self._kind = tk.StringVar(value='Ultra HDR JPEG')
        self._width = tk.StringVar(value='')
        self._height = tk.StringVar(value='')
        self._resize = tk.BooleanVar(value=False)
        self._aspect = tk.BooleanVar(value=True)
        self._resize_axis = tk.StringVar(value='Width')
        self._resize_hint = tk.StringVar()
        self._auto_dimension = tk.StringVar(value='Auto')
        self._quality = tk.StringVar(value='95')
        self._hevc_mode = tk.StringVar(value='Automatic')
        self._hevc_quality = tk.StringVar(value='Best')
        self._bitrate = tk.StringVar(value='20000')
        self._hevc_space = tk.StringVar(value='Match Input')
        self._hevc_profile = tk.StringVar(value='Main10')
        self._hevc_levels = tk.StringVar(value='Full')
        self._jobs = tk.StringVar(value='2')
        self._force = tk.BooleanVar(value=False)
        self._primaries = tk.StringVar(value='P3-D65 ST2084')
        self._pipeline = tk.StringVar(value='LUT')
        self._gamut = tk.StringVar(value='Compress (ACES RGC)')
        self._gm_scale = tk.StringVar(value='1')
        self._gm_gamma = tk.StringVar(value='1.0')
        self._peak = tk.StringVar(value='1000')
        self._white = tk.StringVar(value='120')
        self._bw = tk.BooleanVar(value=False)
        self._rgb_gain = tk.BooleanVar(value=False)
        self._status = tk.StringVar(value='Ready')
        self._count = tk.StringVar(value='0 files')

    def _label(self, parent, text):
        ttk.Label(parent, text=text, style='Section.TLabel').pack(anchor='w', pady=(0, 10))

    def _build_ui(self):
        header = ttk.Frame(self, padding=(24, 16))
        header.pack(fill='x')
        ttk.Label(header, text='HDR Converter', font=('Helvetica Neue', 17, 'bold')).pack(side='left')
        ttk.Label(header, textvariable=self._count, style='Muted.TLabel').pack(side='right')
        self._separator(self).pack(fill='x', padx=24)
        body = ttk.Frame(self, padding=(24, 18, 24, 10))
        body.pack(fill='both', expand=True)
        body.pack_propagate(False)
        body.grid_propagate(False)
        body.columnconfigure(0, weight=1, uniform='body')
        body.columnconfigure(2, weight=1, uniform='body')
        body.rowconfigure(0, weight=1)
        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky='nsew', padx=(0, 20))
        self._separator(body, vertical=True).grid(row=0, column=1, sticky='ns')
        right = ttk.Frame(body)
        right.grid(row=0, column=2, sticky='nsew', padx=(20, 0))
        self._label(left, 'INPUT')
        self._form_row(left, 'Color Space', self._primaries, ['P3-D65 ST2084', 'BT.2020 ST2084'])
        files = ttk.Frame(left)
        files.pack(fill='both', expand=True, pady=(16, 16))
        self._file_table = ttk.Treeview(files, columns=('name', 'resolution', 'size'),
                                        show='headings', selectmode='extended', height=9)
        for column, label, width, anchor in [('name', 'Name', 210, 'w'),
                ('resolution', 'Resolution', 116, 'e'), ('size', 'Size', 82, 'e')]:
            self._file_table.heading(column, text=label, anchor=anchor)
            self._file_table.column(column, width=width, minwidth=60, anchor=anchor,
                                    stretch=column == 'name')
        self._file_table.tag_configure('even', background='#202020')
        self._file_table.tag_configure('odd', background='#242424')
        self._file_table.pack(side='left', fill='both', expand=True)
        self._file_scrollbar = ttk.Scrollbar(files, command=self._file_table.yview)
        self._file_table.configure(yscrollcommand=self._sync_file_scrollbar)
        actions = ttk.Frame(left)
        actions.pack(anchor='e')
        self._file_buttons = []
        for column, (label, command) in enumerate([
                ('Add Files', self._add_files), ('Remove', self._remove_selected),
                ('Clear', self._clear_files)]):
            button = ttk.Button(actions, text=label, command=command)
            button.grid(row=0, column=column, padx=(0 if column == 0 else 8, 0))
            self._file_buttons.append(button)
        if DND_FILES:
            self.drop_target_register(DND_FILES)
            self.dnd_bind('<<Drop>>', lambda e: self._append_paths(self.tk.splitlist(e.data)))
        self._separator(left).pack(fill='x', pady=16)
        self._label(left, 'PRIMARIES')
        primary_row = ttk.Frame(left)
        primary_row.pack(fill='x')
        for n, key in enumerate(DEFAULTS):
            primary_row.columnconfigure(n, weight=1, uniform='grade')
            card = tk.Frame(primary_row, bg=BG, borderwidth=0, highlightthickness=0)
            card.grid(row=0, column=n, sticky='nsew', padx=(0, 10 if n<3 else 0))
            label = tk.Label(card, text=key.capitalize(), bg=BG, fg=MUTED, font=('Helvetica Neue', 11))
            label.pack(anchor='w')
            entry = tk.Entry(card, textvariable=self._grade[key], bg=BG, fg=TEXT,
                             insertbackground=TEXT, highlightthickness=0, borderwidth=0,
                             relief='flat', font=('Menlo', 18), justify='left', width=7)
            entry.pack(fill='x', pady=(8, 5))
            # A wide draggable/scrollable master control, no RGB color wheel.
            strip = tk.Canvas(card, bg=BG, height=13, highlightthickness=0, cursor='sb_h_double_arrow')
            strip.pack(fill='x')
            strip.bind('<Configure>', lambda e, k=key: self._draw_strip(k))
            strip.bind('<ButtonPress-1>', lambda e, k=key: self._begin_drag(e, k))
            strip.bind('<B1-Motion>', lambda e, k=key: self._drag_grade(e, k))
            strip.bind('<Double-Button-1>', lambda e, k=key: self._reset_one(k))
            reset = tk.Label(card, text='Reset', bg=BG, fg=MUTED, cursor='hand2', font=('Helvetica Neue', 10))
            reset.pack(anchor='w', pady=(5, 0))
            reset.bind('<Button-1>', lambda e, k=key: self._reset_one(k))
            self._grade_entries[key] = entry
            self._grade_zones[key] = (card, strip)
            for target in (card, label, entry, strip, reset):
                self._wheel_targets[str(target)] = key
                target.bindtags(('PrimariesWheel', *target.bindtags()))
            entry.bind('<Return>', lambda e, k=key: self._commit_grade(k))
            entry.bind('<FocusOut>', lambda e, k=key: self._commit_grade(k))
            self._grade[key].trace_add('write', lambda *_, k=key: self._draw_strip(k))
        ttk.Frame(left, height=8).pack()

        self._label(right, 'OUTPUT')
        formats = ['Ultra HDR JPEG']
        if _apple_gainmap_available():
            formats.extend(['Adaptive HDR HEIC', 'Apple Gain Map HEIC'])
        formats.append('Single-frame MP4')
        self._form_row(right, 'Format', self._kind, formats)
        self._format_options = ttk.Frame(right)
        self._format_options.pack(fill='x')
        self._format_options.columnconfigure(0, weight=1)
        self._format_options.configure(height=260)
        self._format_options.grid_propagate(False)
        self._jpeg_options = ttk.Frame(self._format_options)
        self._legacy_options = ttk.Frame(self._format_options)
        # Use the same field widths, order, and row spacing for each format.
        for panel in (self._jpeg_options, self._legacy_options):
            self._form_row(panel, 'Quality', self._quality)
            for label, variable in [
                ('Gain Map Scale', self._gm_scale), ('Gain Map Gamma', self._gm_gamma),
                ('HDR Peak (nits)', self._peak), ('SDR White (nits)', self._white)]:
                if panel is self._legacy_options and variable is self._gm_gamma:
                    continue
                self._form_row(panel, label, variable)
        flags = ttk.Frame(self._jpeg_options)
        flags.pack(fill='x', pady=(2, 0))
        ttk.Checkbutton(flags, text='B&W SDR Base', variable=self._bw).pack(side='left')
        ttk.Checkbutton(flags, text='Force RGB Gain Map', variable=self._rgb_gain).pack(side='right')
        self._hevc_options = ttk.Frame(self._format_options)
        self._form_row(self._hevc_options, 'Color Space', self._hevc_space, ['Match Input', 'BT.2020', 'P3-D65'])
        self._form_row(self._hevc_options, 'Encoding Profile', self._hevc_profile, ['Main10', 'Main10 4:2:2'])
        self._form_row(self._hevc_options, 'Data Levels', self._hevc_levels, ['Full', 'Video'])
        self._form_row(self._hevc_options, 'Quality', self._hevc_mode, ['Automatic', 'Restrict to'])
        quality_options = ttk.Frame(self._hevc_options)
        quality_options.pack(fill='x')
        quality_options.columnconfigure(0, weight=1)
        self._hevc_auto = ttk.Frame(quality_options)
        self._form_row(self._hevc_auto, 'Preset', self._hevc_quality, ['Best', 'High', 'Medium', 'Low'])
        self._hevc_restrict = ttk.Frame(quality_options)
        self._form_row(self._hevc_restrict, 'Kb/s', self._bitrate)
        for panel in (self._jpeg_options, self._legacy_options, self._hevc_options):
            panel.grid(row=0, column=0, sticky='new')
        for panel in (self._hevc_auto, self._hevc_restrict):
            panel.grid(row=0, column=0, sticky='ew')
        self._separator(right).pack(fill='x', pady=14)
        resize_bar = ttk.Frame(right)
        resize_bar.pack(fill='x')
        self._resize_button = ttk.Checkbutton(resize_bar, text='Resize', variable=self._resize, command=self._update_resize)
        self._resize_button.pack(side='left')
        self._size_fields = ttk.Frame(right)
        self._size_fields.pack(fill='x')
        self._width_entry = self._form_row(self._size_fields, 'Width', self._width)
        self._height_entry = self._form_row(self._size_fields, 'Height', self._height)
        self._aspect_button = ttk.Checkbutton(resize_bar, text='Lock Aspect Ratio', variable=self._aspect,
                                              command=self._update_resize)
        self._aspect_button.pack(side='right')
        self._resize_axis_control = self._form_row(self._size_fields, 'Resize By', self._resize_axis, ['Width', 'Height'])
        self._resize_axis_control.bind('<<ComboboxSelected>>', self._update_resize)
        ttk.Label(self._size_fields, textvariable=self._resize_hint, style='Muted.TLabel',
                  font=('Helvetica Neue', 10)).pack(anchor='w', pady=(3, 0))
        self._update_resize()
        self._bottom_settings = ttk.Frame(right)
        self._bottom_settings.pack(fill='x', side='bottom', pady=(12, 0))
        self._form_row(self._bottom_settings, 'Pipeline', self._pipeline, ['LUT', 'Parametric'])
        self._form_row(self._bottom_settings, 'Gamut', self._gamut, ['Compress (ACES RGC)', 'Clip'])
        self._form_row(self._bottom_settings, 'Parallel Jobs', self._jobs)
        ttk.Checkbutton(self._bottom_settings, text='Overwrite', variable=self._force).pack(anchor='w', pady=(4, 0))
        self._separator(self).pack(fill='x', padx=24)
        footer = ttk.Frame(self, padding=(24, 14))
        footer.pack(fill='x')
        ttk.Label(footer, text='Location', style='Muted.TLabel', width=9).pack(side='left')
        self._location_entry = ttk.Entry(footer, textvariable=self._out_var, font=('Helvetica Neue', 12))
        self._location_entry.pack(side='left', fill='x', expand=True)
        ttk.Button(footer, text='Browse', command=self._browse_out).pack(side='left', padx=8)
        self._convert_btn = ttk.Button(footer, text='Render', style='Export.TButton',
                                       command=self._start, state='disabled')
        self._convert_btn.pack(side='right')
        status = ttk.Frame(self, padding=(24, 0, 24, 14))
        status.pack(fill='x')
        self._progress = ttk.Progressbar(status, maximum=1)
        self._progress.pack(fill='x', pady=(0, 9))
        ttk.Label(status, textvariable=self._status, style='Muted.TLabel').pack(side='left')
        log = tk.Label(status, text='Log', bg=BG, fg=MUTED, cursor='hand2')
        log.pack(side='right')
        log.bind('<Button-1>', lambda _: self._show_log())

    def _form_row(self, parent, label, var, choices=None):
        row = ttk.Frame(parent)
        row.pack(fill='x', pady=4)
        ttk.Label(row, text=label, width=17).pack(side='left')
        widget = (ttk.Combobox(row, textvariable=var, values=choices, state='readonly', width=18,
                               font=('Helvetica Neue', 12))
                  if choices else ttk.Entry(row, textvariable=var, width=18, justify='right',
                                             font=('Helvetica Neue', 12)))
        widget.pack(side='right', fill='x', expand=True)
        return widget

    def _update_output_controls(self):
        for panel in (self._jpeg_options, self._legacy_options, self._hevc_options):
            panel.grid_remove()
        active = {'Ultra HDR JPEG': self._jpeg_options,
                  'Adaptive HDR HEIC': self._jpeg_options,
                  'Apple Gain Map HEIC': self._legacy_options,
                  'Single-frame MP4': self._hevc_options}[self._kind.get()]
        active.grid()
        self._update_hevc_quality()

    def _update_hevc_quality(self):
        self._hevc_auto.grid_remove()
        self._hevc_restrict.grid_remove()
        active = self._hevc_auto if self._hevc_mode.get() == 'Automatic' else self._hevc_restrict
        active.grid()

    def _update_resize(self, _event=None):
        enabled, locked = self._resize.get(), self._aspect.get()
        axis = self._resize_axis.get()
        for name, entry, variable in [('Width', self._width_entry, self._width),
                                      ('Height', self._height_entry, self._height)]:
            automatic = enabled and locked and name != axis
            desired_variable = self._auto_dimension if automatic else variable
            if entry.cget('textvariable') != str(desired_variable):
                entry.configure(textvariable=desired_variable)
            entry.state(['!disabled'] if enabled and not automatic else ['disabled'])
        self._aspect_button.state(['!disabled'] if enabled else ['disabled'])
        self._resize_axis_control.configure(state='readonly' if enabled and locked else 'disabled')
        self._resize_hint.set(('Enable Resize to set dimensions.' if not enabled else
                               'Enter pixels or % (1920 / 50%).' +
                               (f' {"Height" if axis == "Width" else "Width"} is automatic.' if locked else '')))

    def _responsive_buttons(self, widget):
        if isinstance(widget, (ttk.Button, ttk.Checkbutton)):
            widget.bindtags(('ResponsiveButton', *widget.bindtags()))
        for child in widget.winfo_children():
            self._responsive_buttons(child)

    def _activate_button(self, event):
        widget = event.widget
        if not widget.instate(['disabled']):
            widget.state(['pressed'])
            widget.invoke()
            self.after(75, lambda: widget.state(['!pressed']) if widget.winfo_exists() else None)
        return 'break'

    def _draw_strip(self, key):
        zone = self._grade_zones.get(key)
        if not zone:
            return
        strip = zone[1]
        strip.delete('all')
        w = strip.winfo_width()
        strip.create_line(0, 6, w, 6, fill=LINE, width=2)
        try:
            value = float(self._grade[key].get())
            span = 25. if key == 'offset' else 1.
            position = max(3, min(w-3, w/2 + (value-DEFAULTS[key])/span * w/2))
            strip.create_line(w/2, 6, position, 6, fill=ACCENT, width=2)
            strip.create_line(position, 2, position, 10, fill=TEXT, width=2)
        except ValueError:
            pass

    def _dispatch_wheel(self, event, direction=None):
        # Use pointer location rather than focus; controls work without clicking.
        key = None
        x, y = self.winfo_pointerxy()
        for candidate, (card, _) in self._grade_zones.items():
            if (card.winfo_rootx() <= x < card.winfo_rootx()+card.winfo_width()
                    and card.winfo_rooty() <= y < card.winfo_rooty()+card.winfo_height()):
                key = candidate
                break
        if key is None:
            key = self._wheel_targets.get(str(event.widget))
        if key is None:
            return None
        self._wheel(event, key, direction)
        return 'break'

    def _wheel(self, event, key, direction=None):
        if direction is None:
            delta = getattr(event, 'delta', 0)
            if not delta:
                return 'break'
            # A detent is ±120 on Windows and ±1 on macOS. Some macOS mice
            # still send ±120; normalize both instead of jumping 120 steps.
            steps = max(1, int(abs(delta)/120)) if abs(delta) >= 120 else 1
            direction = steps if delta > 0 else -steps
        try:
            value = float(self._grade[key].get())
        except ValueError:
            value = DEFAULTS[key]
        self._set_grade(key, value + direction * (1. if key=='offset' else .01))
        return 'break'

    def _set_grade(self, key, value):
        lo, hi = LIMITS[key]
        self._grade[key].set(f'{max(lo,min(hi,round(value,2))):.2f}')

    def _begin_drag(self, event, key):
        try:
            value = float(self._grade[key].get())
        except ValueError:
            value = DEFAULTS[key]
        self._drag_start = key, event.x_root, value

    def _drag_grade(self, event, key):
        if self._drag_start and self._drag_start[0] == key:
            _, start, value = self._drag_start
            steps = int((event.x_root-start)/4)
            self._set_grade(key, value+steps*(1. if key=='offset' else .01))

    def _commit_grade(self, key):
        try:
            value = float(self._grade[key].get())
            Primaries(**{k: float(v.get()) for k,v in self._grade.items()}).validate()
        except ValueError:
            return
        self._grade[key].set(f'{value:.2f}')

    def _reset_one(self, key):
        self._grade[key].set(f'{DEFAULTS[key]:.2f}')

    def _collect_settings(self):
        hevc = self._kind.get() == 'Single-frame MP4'
        try:
            width = height = 0
            if self._resize.get():
                if not self._aspect.get() or self._resize_axis.get() == 'Width':
                    width = parse_dimension(self._width.get())
                if not self._aspect.get() or self._resize_axis.get() == 'Height':
                    height = parse_dimension(self._height.get())
            options = dict(
                grade=Primaries(**{k: float(v.get()) for k,v in self._grade.items()}),
                input_color_space='p3' if self._primaries.get() == 'P3-D65 ST2084' else 'bt2020',
                transfer='pq', width=width, height=height,
                keep_aspect=self._aspect.get(), pipeline=self._pipeline.get().lower(),
                gamut='clip' if self._gamut.get() == 'Clip' else 'compress')
            # Ignore hidden format options entirely, including invalid edit text.
            if hevc:
                options.update(hevc_color_space={'Match Input': 'match', 'BT.2020': 'bt2020', 'P3-D65': 'p3'}[self._hevc_space.get()],
                               hevc_profile='main422-10' if self._hevc_profile.get() == 'Main10 4:2:2' else 'main10',
                               hevc_data_levels=self._hevc_levels.get().lower(),
                               hevc_rate_control='bitrate' if self._hevc_mode.get()=='Restrict to' else 'automatic',
                               hevc_quality=self._hevc_quality.get().lower(),
                               bitrate_kbps=int(self._bitrate.get()) if self._hevc_mode.get()=='Restrict to' else 20000)
            elif self._kind.get() == 'Apple Gain Map HEIC':
                options.update(quality=int(self._quality.get()), gainmap_scale=int(self._gm_scale.get()),
                               peak_nits=float(self._peak.get()), sdr_tm_white=float(self._white.get()))
            else:
                options.update(quality=int(self._quality.get()), gainmap_scale=int(self._gm_scale.get()),
                               gainmap_gamma=float(self._gm_gamma.get()), peak_nits=float(self._peak.get()),
                               sdr_tm_white=float(self._white.get()), force_rgb_gainmap=self._rgb_gain.get(),
                               bw_sdr=self._bw.get())
            settings = Settings(**options)
            settings.validate()
            return settings
        except (ValueError,tk.TclError) as exc:
            raise ValueError(str(exc)) from exc

    def _add_files(self):
        paths = filedialog.askopenfilenames(title='Add Images', filetypes=[
            ('Images',' '.join('*'+ext for ext in sorted(SUPPORTED_EXTENSIONS))),('All Files','*')])
        self._append_paths(paths)

    def _append_paths(self, paths):
        if self._exporting:
            return
        known = set(self._files)
        for raw in paths:
            path = Path(raw).resolve()
            for item in sorted(path.iterdir()) if path.is_dir() else [path]:
                if item.is_file() and item.suffix.lower() in SUPPORTED_EXTENSIONS and item not in known:
                    self._files.append(item)
                    known.add(item)
                    iid = str(item)
                    self._file_table.insert('', 'end', iid=iid, values=(item.name, '—', '—'),
                                            tags=('odd' if len(self._files) % 2 == 0 else 'even',))
                    self._metadata_pool.submit(self._read_file_info, item)
        self._update_convert_btn()

    def _read_file_info(self, path):
        try:
            width, height, size = inspect_image(path, self._cache)
            self._queue.put(('metadata', (str(path), f'{width} × {height}', self._format_size(size))))
        except Exception as exc:
            self._queue.put(('metadata', (str(path), 'Unavailable', '—')))
            self._queue.put(('metadata_error', f'{path.name}: {exc}'))

    @staticmethod
    def _format_size(size):
        for unit in ('B', 'KB', 'MB', 'GB'):
            if size < 1024 or unit == 'GB':
                return f'{size:.1f} {unit}' if unit != 'B' else f'{size} B'
            size /= 1024

    def _remove_selected(self):
        if self._exporting:
            return
        for iid in self._file_table.selection():
            self._file_table.delete(iid)
            self._files.remove(Path(iid))
        self._update_convert_btn()

    def _clear_files(self):
        if self._exporting:
            return
        self._files.clear()
        for iid in self._file_table.get_children():
            self._file_table.delete(iid)
        self._update_convert_btn()

    def _update_convert_btn(self):
        count = len(self._files)
        self._count.set(f'{count} file' + ('' if count == 1 else 's'))
        if not self._exporting:
            self._convert_btn.configure(text='Render',state='normal' if self._files else 'disabled',command=self._start)

    def _sync_file_scrollbar(self, first, last):
        self._file_scrollbar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            self._file_scrollbar.pack_forget()
        elif not self._file_scrollbar.winfo_manager():
            self._file_scrollbar.pack(side='right', fill='y', padx=(8, 0))

    def _output_directory(self):
        value = self._out_var.get().strip()
        return None if not value or value == 'Input Location' else Path(value).expanduser()

    def _browse_out(self):
        folder = filedialog.askdirectory(title='Output Location')
        if folder:
            self._out_var.set(folder)

    def _start(self):
        if self._exporting or not self._files:
            return
        try:
            settings = self._collect_settings()
            jobs = int(self._jobs.get())
            if not 1 <= jobs <= 8:
                raise ValueError('Parallel Jobs must be between 1 and 8.')
            kind = OUTPUT_FORMATS[self._kind.get()]
            if kind in {'apple_gainmap', 'apple_gainmap_legacy'}:
                if not _apple_gainmap_available():
                    raise ValueError('Apple Gain Map HEIC export requires macOS 15 or newer.')
            out = self._output_directory()
            if out and not out.is_dir():
                raise ValueError('Output location does not exist.')
            suffix = {'hevc': '.mp4', 'uhdr': '.uhdr.jpg',
                      'apple_gainmap': '.heic', 'apple_gainmap_legacy': '.legacy.heic'}[kind]
            destinations = [(out or p.parent)/(p.stem+suffix) for p in self._files]
            if len(set(destinations)) != len(destinations):
                raise ValueError('Duplicate output names. Render matching filenames separately.')
        except ValueError as exc:
            messagebox.showerror('Render',str(exc),parent=self)
            return
        force = self._force.get()
        files = list(self._files)
        self._exporting = True
        self._done = self._success = self._errors = 0
        self._cancel_event.clear()
        self._progress.configure(maximum=len(files),value=0)
        self._convert_btn.configure(text='Stop',command=self._cancel)
        self._status.set('Rendering')
        def one(src,dst):
            if self._cancel_event.is_set():
                return 'skip',src,'Cancelled'
            try:
                export_image(self._cache.get(src),dst,settings,kind,force)
                return 'ok',src,str(dst)
            except Exception as exc:
                return 'error',src,str(exc)
        def run():
            with ThreadPoolExecutor(max_workers=jobs) as pool:
                futures = [pool.submit(one,src,dst) for src,dst in zip(files,destinations)]
                for future in as_completed(futures):
                    self._queue.put(('file',future.result()))
            self._queue.put(('done',len(files)))
        threading.Thread(target=run,daemon=True).start()

    def _cancel(self):
        self._cancel_event.set()
        self._convert_btn.configure(text='Stopping',state='disabled')

    def _poll(self):
        if self._closing:
            return
        try:
            while True:
                kind,data = self._queue.get_nowait()
                if kind == 'metadata':
                    iid, resolution, size = data
                    if self._file_table.exists(iid):
                        self._file_table.item(iid, values=(Path(iid).name, resolution, size))
                elif kind == 'metadata_error':
                    self._logs.append(data)
                elif kind=='file':
                    status,src,detail = data
                    self._done += 1
                    self._success += status=='ok'
                    self._errors += status=='error'
                    self._progress['value'] = self._done
                    self._logs.append(f'[{status.upper()}] {src.name}\n{detail}')
                    self._status.set(f'{self._done}/{len(self._files)}   {self._success} completed   {self._errors} failed')
                elif kind=='done':
                    self._exporting = False
                    cancelled = data-self._success-self._errors
                    self._status.set(f'{self._success} completed   {self._errors} failed'+(f'   {cancelled} cancelled' if cancelled else ''))
                    self._update_convert_btn()
        except queue.Empty:
            pass
        self.after(50,self._poll)

    def _show_log(self):
        win = tk.Toplevel(self)
        win.title('Render Log')
        win.geometry('760x420')
        text = tk.Text(win,bg=BG,fg=TEXT,font=('Menlo',11),wrap='word',padx=16,pady=16,
                       borderwidth=0,highlightthickness=0)
        text.pack(fill='both',expand=True)
        text.insert('end','\n\n'.join(self._logs))
        text.configure(state='disabled')

    def _close(self):
        if self._exporting:
            self._cancel()
            self.after(150,self._close)
            return
        self._closing = True
        self._metadata_pool.shutdown(wait=False, cancel_futures=True)
        self.destroy()


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--verify-runtime':
        from diagnostics import verify_runtime
        verify_runtime(sys.argv[2])
        raise SystemExit(0)
    app=App()
    for arg in sys.argv[1:]:
        if Path(arg).exists():
            app._append_paths([arg])
    app.mainloop()
