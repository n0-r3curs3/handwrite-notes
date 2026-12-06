import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import os
import sys
import json
import threading

# Ensure we are running in the script's directory so imports and file lookups work
os.chdir(os.path.dirname(os.path.abspath(__file__)))

import config
from handwriter import HandwritingGenerator

class HandwritingGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Handwriting Generator")
        self.root.geometry("650x800")

        # Minimize terminal window
        self.minimize_terminal()
        self.font_paths = self.discover_fonts()
        self.font_vars = {}

        # Status Bar
        self.status_var = tk.StringVar(value="Ready")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor="w")
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

        # Main container with scrollbar
        main_frame = ttk.Frame(root)
        main_frame.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(main_frame)
        scrollbar = ttk.Scrollbar(main_frame, orient="vertical", command=self.canvas.yview)
        self.scrollable_frame = ttk.Frame(self.canvas)

        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.root.bind_all(sequence, self.on_mousewheel, add="+")

        # --- File Selection ---
        file_frame = ttk.LabelFrame(self.scrollable_frame, text="Input File")
        file_frame.pack(fill="x", padx=10, pady=5)
        
        self.input_path_var = tk.StringVar()
        ttk.Entry(file_frame, textvariable=self.input_path_var).pack(side="left", fill="x", expand=True, padx=5, pady=5)
        ttk.Button(file_frame, text="Browse", command=self.browse_input).pack(side="right", padx=5, pady=5)

        # --- General Settings ---
        gen_frame = ttk.LabelFrame(self.scrollable_frame, text="General Settings")
        gen_frame.pack(fill="x", padx=10, pady=5)

        self.settings = {}
        
        def add_entry(parent, label, key, default, row):
            ttk.Label(parent, text=label).grid(row=row, column=0, padx=5, pady=2, sticky="w")
            var = tk.StringVar(value=str(default))
            ttk.Entry(parent, textvariable=var).grid(row=row, column=1, padx=5, pady=2, sticky="ew")
            self.settings[key] = var
            return row + 1

        r = 0
        r = add_entry(gen_frame, "Base Font Size:", "BASE_FONT_SIZE", config.BASE_FONT_SIZE, r)
        r = add_entry(gen_frame, "Line Spacing:", "LINE_SPACING", config.LINE_SPACING, r)
        r = add_entry(gen_frame, "DPI:", "DPI", config.DPI, r)

        ttk.Label(gen_frame, text="Fonts:").grid(row=r, column=0, padx=5, pady=2, sticky="w")
        self.font_button = ttk.Menubutton(gen_frame, text="All fonts")
        self.font_menu = tk.Menu(self.font_button, tearoff=False)
        self.font_button["menu"] = self.font_menu
        self.font_button.grid(row=r, column=1, padx=5, pady=2, sticky="w")
        for font_path in self.font_paths:
            name = os.path.splitext(os.path.basename(font_path))[0]
            selected = tk.BooleanVar(value=True)
            self.font_vars[font_path] = selected
            self.font_menu.add_checkbutton(
                label=name,
                variable=selected,
                command=lambda path=font_path: self.on_font_toggle(path),
            )
        self.update_font_button()
        r += 1

        ttk.Label(gen_frame, text="Glyph variation:").grid(row=r, column=0, padx=5, pady=2, sticky="w")
        self.glyph_mode_var = tk.StringVar(value="font_only")
        glyph_mode_combo = ttk.Combobox(
            gen_frame,
            textvariable=self.glyph_mode_var,
            state="readonly",
            values=("glyph_only", "font_only", "both"),
        )
        glyph_mode_combo.grid(row=r, column=1, padx=5, pady=2, sticky="ew")
        r += 1
        
        # Margins
        ttk.Label(gen_frame, text="Margins (L, T, R, B):").grid(row=r, column=0, padx=5, pady=2, sticky="w")
        margin_frame = ttk.Frame(gen_frame)
        margin_frame.grid(row=r, column=1, padx=5, pady=2, sticky="ew")
        self.margins_vars = []
        for m in config.MARGINS:
            v = tk.StringVar(value=str(m))
            ttk.Entry(margin_frame, textvariable=v, width=5).pack(side="left", padx=2)
            self.margins_vars.append(v)
        r += 1

        # Paper Size
        ttk.Label(gen_frame, text="Paper Size:").grid(row=r, column=0, padx=5, pady=2, sticky="w")
        self.paper_size_var = tk.StringVar(value="A4")
        paper_combo = ttk.Combobox(gen_frame, textvariable=self.paper_size_var, state="readonly")
        paper_combo['values'] = list(config.PAPER_SIZES.keys()) + ["Custom"]
        paper_combo.grid(row=r, column=1, padx=5, pady=2, sticky="ew")
        paper_combo.bind("<<ComboboxSelected>>", self.on_paper_size_change)
        r += 1

        # Canvas Size
        ttk.Label(gen_frame, text="Canvas Size (W, H):").grid(row=r, column=0, padx=5, pady=2, sticky="w")
        canvas_frame = ttk.Frame(gen_frame)
        canvas_frame.grid(row=r, column=1, padx=5, pady=2, sticky="ew")
        self.canvas_vars = []
        for s in config.CANVAS_SIZE:
            v = tk.StringVar(value=str(s))
            ttk.Entry(canvas_frame, textvariable=v, width=8).pack(side="left", padx=2)
            v.trace_add("write", self.check_custom_size)
            self.canvas_vars.append(v)
        r += 1

        # --- Variance Settings ---
        var_frame = ttk.LabelFrame(self.scrollable_frame, text="Variance Settings")
        var_frame.pack(fill="x", padx=10, pady=5)

        self.variance_vars = {}

        def add_scale(parent, label, key, default, from_, to_, row, resolution=0.1):
            ttk.Label(parent, text=label).grid(row=row, column=0, padx=5, pady=2, sticky="w")
            var = tk.DoubleVar(value=default)
            self.variance_vars[key] = var
            
            scale = ttk.Scale(parent, from_=from_, to=to_, variable=var, orient="horizontal")
            scale.grid(row=row, column=1, padx=5, pady=2, sticky="ew")
            
            # Determine precision based on resolution
            precision = 3 if resolution < 0.01 else 2
            
            # Editable Entry
            entry_var = tk.StringVar()
            entry = ttk.Entry(parent, textvariable=entry_var, width=6)
            entry.grid(row=row, column=2, padx=5, pady=2)
            
            def update_entry(*args):
                try: entry_var.set(f"{var.get():.{precision}f}")
                except: pass
            
            update_entry() # Initial value
            var.trace_add("write", update_entry)
            
            def update_var(event=None):
                try: var.set(float(entry_var.get()))
                except ValueError: pass
            
            entry.bind('<Return>', update_var)
            entry.bind('<FocusOut>', update_var)
            
            return row + 1

        r = 0
        # Spacing
        r = add_scale(var_frame, "Letter Spacing Sigma:", "letter_spacing_sigma", config.VARIANCE['letter_spacing_sigma'], 0, 5, r)
        r = add_scale(var_frame, "Word Spacing Sigma:", "word_spacing_sigma", config.VARIANCE['word_spacing_sigma'], 0, 30, r)
        r = add_scale(var_frame, "Line Indent Sigma:", "line_indent_sigma", config.VARIANCE['line_indent_sigma'], 0, 20, r)
        
        # Transforms
        r = add_scale(var_frame, "Font Size Sigma:", "font_size_sigma", config.VARIANCE['font_size_sigma'], 0, 5, r)
        r = add_scale(var_frame, "Rotation Sigma:", "rotation_sigma", config.VARIANCE['rotation_sigma'], 0, 10, r)
        
        # Jitter
        r = add_scale(var_frame, "Word Vertical Jitter:", "word_vertical_jitter", config.VARIANCE['word_vertical_jitter'], 0, 10, r)
        r = add_scale(var_frame, "Char Vertical Jitter:", "char_vertical_jitter", config.VARIANCE['char_vertical_jitter'], 0, 5, r)
        
        # Drift
        r = add_scale(var_frame, "Line Drift Amp:", "line_drift_amplitude", config.VARIANCE['line_drift_amplitude'], 0, 10, r)
        r = add_scale(var_frame, "Line Drift Freq:", "line_drift_frequency", config.VARIANCE['line_drift_frequency'], 0, 0.05, r, resolution=0.001)
        
        # Scaling Limits
        r = add_scale(var_frame, "Min Word Space Scale:", "min_word_space_scale", config.VARIANCE['min_word_space_scale'], 0.1, 2.0, r)
        r = add_scale(var_frame, "Max Word Space Scale:", "max_word_space_scale", config.VARIANCE['max_word_space_scale'], 0.1, 3.0, r)
        r = add_scale(var_frame, "Min Letter Space Scale:", "min_letter_space_scale", config.VARIANCE['min_letter_space_scale'], 0.1, 2.0, r)
        r = add_scale(var_frame, "Max Letter Space Scale:", "max_letter_space_scale", config.VARIANCE['max_letter_space_scale'], 0.1, 3.0, r)

        # Ink Pressure (Range)
        ttk.Label(var_frame, text="Ink Pressure Range (Min, Max):").grid(row=r, column=0, padx=5, pady=2, sticky="w")
        ip_frame = ttk.Frame(var_frame)
        ip_frame.grid(row=r, column=1, padx=5, pady=2, sticky="ew")
        self.ink_min = tk.IntVar(value=config.VARIANCE['ink_pressure_range'][0])
        self.ink_max = tk.IntVar(value=config.VARIANCE['ink_pressure_range'][1])
        ttk.Entry(ip_frame, textvariable=self.ink_min, width=5).pack(side="left", padx=2)
        ttk.Entry(ip_frame, textvariable=self.ink_max, width=5).pack(side="left", padx=2)
        r += 1

        # --- Action Buttons ---
        btn_frame = ttk.Frame(self.root)
        btn_frame.pack(fill="x", padx=10, pady=10)
        ttk.Button(btn_frame, text="Reset Defaults", command=self.reset_defaults).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="Load Config", command=self.load_config).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="Save Config", command=self.save_config).pack(side="left", padx=5)
        self.generate_btn = ttk.Button(btn_frame, text="Generate PDF", command=self.generate)
        self.generate_btn.pack(side="right", padx=20)

    def minimize_terminal(self):
        try:
            if sys.platform == "win32":
                import ctypes
                ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 6)
            elif sys.platform == "darwin":
                os.system("osascript -e 'tell application \"Terminal\" to set miniaturized of front window to true'")
        except Exception:
            pass

    def discover_fonts(self):
        font_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
        fonts = [
            os.path.join(font_dir, name)
            for name in (os.listdir(font_dir) if os.path.isdir(font_dir) else [])
            if name.lower().endswith(".ttf")
        ]
        if not fonts:
            if sys.platform == "win32":
                fallback = "C:\\Windows\\Fonts\\arial.ttf"
            elif sys.platform == "darwin":
                fallback = "/Library/Fonts/Arial.ttf"
            else:
                fallback = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
            fonts = [fallback]
        return sorted(fonts, key=lambda path: os.path.basename(path).lower())

    def selected_font_paths(self):
        return [path for path, selected in self.font_vars.items() if selected.get()]

    def update_font_button(self):
        selected_count = len(self.selected_font_paths())
        total_count = len(self.font_vars)
        if selected_count == total_count:
            label = f"All fonts ({total_count})"
        else:
            label = f"{selected_count} of {total_count} fonts"
        self.font_button.config(text=label)

    def on_font_toggle(self, font_path):
        if not self.selected_font_paths():
            self.font_vars[font_path].set(True)
            self.status_var.set("At least one font must be selected; selection restored.")
        self.update_font_button()

    def on_mousewheel(self, event):
        widget = event.widget
        while widget is not None and widget != self.scrollable_frame:
            widget = getattr(widget, "master", None)
        if widget != self.scrollable_frame:
            return

        if getattr(event, "num", None) == 4:
            amount = -1
        elif getattr(event, "num", None) == 5:
            amount = 1
        else:
            delta = getattr(event, "delta", 0)
            amount = -int(delta / 120) if abs(delta) >= 120 else (-1 if delta > 0 else 1)
        self.canvas.yview_scroll(amount, "units")
        return "break"

    def browse_input(self):
        filename = filedialog.askopenfilename(filetypes=[("Text/Word/PDF Files", "*.txt *.docx *.pdf")])
        if filename:
            self.input_path_var.set(filename)

    def get_current_settings(self):
        return {
            'BASE_FONT_SIZE': self.settings['BASE_FONT_SIZE'].get(),
            'LINE_SPACING': self.settings['LINE_SPACING'].get(),
            'DPI': self.settings['DPI'].get(),
            'MARGINS': [v.get() for v in self.margins_vars],
            'CANVAS_SIZE': [v.get() for v in self.canvas_vars],
            'VARIANCE': {k: v.get() for k, v in self.variance_vars.items()},
            'INK_PRESSURE': (self.ink_min.get(), self.ink_max.get()),
            'FONTS': [os.path.basename(path) for path in self.selected_font_paths()],
            'GLYPH_MODE': self.glyph_mode_var.get(),
        }

    def save_config(self):
        try:
            filename = filedialog.asksaveasfilename(
                defaultextension=".json",
                filetypes=[("JSON Config", "*.json")]
            )
            if not filename: return
            
            data = self.get_current_settings()
            with open(filename, 'w') as f:
                json.dump(data, f, indent=4)
            messagebox.showinfo("Success", "Configuration saved.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save config: {e}")

    def load_config(self):
        try:
            filename = filedialog.askopenfilename(filetypes=[("JSON Config", "*.json")])
            if not filename: return
            
            with open(filename, 'r') as f:
                data = json.load(f)
            
            if 'BASE_FONT_SIZE' in data: self.settings['BASE_FONT_SIZE'].set(data['BASE_FONT_SIZE'])
            if 'LINE_SPACING' in data: self.settings['LINE_SPACING'].set(data['LINE_SPACING'])
            if 'DPI' in data: self.settings['DPI'].set(data['DPI'])
            
            if 'MARGINS' in data:
                for i, v in enumerate(data['MARGINS']):
                    if i < len(self.margins_vars): self.margins_vars[i].set(v)
            
            if 'CANVAS_SIZE' in data:
                for i, v in enumerate(data['CANVAS_SIZE']):
                    if i < len(self.canvas_vars): self.canvas_vars[i].set(v)
            
            if 'VARIANCE' in data:
                for k, v in data['VARIANCE'].items():
                    if k in self.variance_vars:
                        self.variance_vars[k].set(v)
            
            if 'INK_PRESSURE' in data:
                self.ink_min.set(data['INK_PRESSURE'][0])
                self.ink_max.set(data['INK_PRESSURE'][1])

            if 'FONTS' in data:
                saved_names = set(data['FONTS'])
                available_names = {os.path.basename(path) for path in self.font_vars}
                if saved_names and saved_names.issubset(available_names):
                    for path in self.font_vars:
                        self.font_vars[path].set(os.path.basename(path) in saved_names)
                    self.update_font_button()
                else:
                    for selected in self.font_vars.values():
                        selected.set(True)
                    self.update_font_button()

            if data.get('GLYPH_MODE') in {'glyph_only', 'font_only', 'both'}:
                self.glyph_mode_var.set(data['GLYPH_MODE'])
                
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load config: {e}")

    def reset_defaults(self):
        self.settings['BASE_FONT_SIZE'].set(config.BASE_FONT_SIZE)
        self.settings['LINE_SPACING'].set(config.LINE_SPACING)
        self.settings['DPI'].set(config.DPI)
        
        for i, m in enumerate(config.MARGINS):
            self.margins_vars[i].set(m)
            
        for i, s in enumerate(config.CANVAS_SIZE):
            self.canvas_vars[i].set(s)
            
        for k, v in config.VARIANCE.items():
            if k in self.variance_vars:
                self.variance_vars[k].set(v)
        
        self.ink_min.set(config.VARIANCE['ink_pressure_range'][0])
        self.ink_max.set(config.VARIANCE['ink_pressure_range'][1])
        for selected in self.font_vars.values():
            selected.set(True)
        self.update_font_button()
        self.glyph_mode_var.set("font_only")

    def generate(self):
        try:
            input_path = self.input_path_var.get()
            if not input_path or not os.path.exists(input_path):
                messagebox.showerror("Error", "Please select a valid input file.")
                return

            # Ask for output path before starting
            output_path = filedialog.asksaveasfilename(
                defaultextension=".pdf",
                filetypes=[("PDF Documents", "*.pdf")],
                initialfile=os.path.splitext(os.path.basename(input_path))[0] + "_handwritten.pdf"
            )
            if not output_path:
                return # User cancelled the save dialog

            # Gather settings from GUI (must be done on main thread)
            try:
                gen_config = {
                    'base_font_size': float(self.settings['BASE_FONT_SIZE'].get()),
                    'line_spacing': float(self.settings['LINE_SPACING'].get()),
                    'dpi': int(self.settings['DPI'].get()),
                    'margins': tuple(float(v.get()) for v in self.margins_vars),
                    'canvas_size': tuple(int(v.get()) for v in self.canvas_vars),
                }

                var_config = {}
                for k, v in self.variance_vars.items():
                    var_config[k] = v.get()
                
                var_config['ink_pressure_range'] = (self.ink_min.get(), self.ink_max.get())
            except ValueError:
                messagebox.showerror("Error", "Invalid settings. Please check your inputs.")
                return
            fonts = self.selected_font_paths()
            if not fonts:
                messagebox.showerror("Error", "Please select at least one font.")
                return

            self.status_var.set("Generating PDF... Please wait.")
            self.generate_btn.config(state="disabled")
            
            # Run generation in a separate thread to keep GUI responsive
            threading.Thread(target=self._run_generation_thread, args=(input_path, gen_config, var_config, output_path, fonts, self.glyph_mode_var.get()), daemon=True).start()

        except Exception as e:
            self.generate_btn.config(state="normal")
            self.status_var.set("Error")
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")

    def _run_generation_thread(self, input_path, gen_config, var_config, output_path, fonts, glyph_mode="font_only"):
        try:
            generator = HandwritingGenerator(
                font_paths=fonts,
                base_font_size=gen_config['base_font_size'],
                canvas_size=gen_config['canvas_size'],
                dpi=gen_config['dpi'],
                margins=gen_config['margins'],
                line_spacing=gen_config['line_spacing'],
                variance=var_config,
                glyph_mode=glyph_mode
            )
            
            generator.convert_file_to_pdf(input_path, output_path)
            
            # Update GUI on main thread
            self.root.after(0, self._generation_success, output_path)

        except Exception as e:
            self.root.after(0, self._generation_error, str(e))

    def _generation_success(self, output_path):
        self.generate_btn.config(state="normal")
        self.status_var.set("Ready")
        messagebox.showinfo("Success", f"PDF generated successfully:\n{output_path}")

    def _generation_error(self, error_msg):
        self.generate_btn.config(state="normal")
        self.status_var.set("Error")
        messagebox.showerror("Error", f"An error occurred:\n{error_msg}")

    def on_paper_size_change(self, event=None):
        size_name = self.paper_size_var.get()
        if size_name in config.PAPER_SIZES:
            w, h = config.PAPER_SIZES[size_name]
            if len(self.canvas_vars) >= 2:
                self.canvas_vars[0].set(str(w))
                self.canvas_vars[1].set(str(h))

    def check_custom_size(self, *args):
        try:
            w = int(self.canvas_vars[0].get())
            h = int(self.canvas_vars[1].get())
            current = (w, h)
            
            found = False
            for name, size in config.PAPER_SIZES.items():
                if size == current:
                    if self.paper_size_var.get() != name:
                        self.paper_size_var.set(name)
                    found = True
                    break
            
            if not found and self.paper_size_var.get() != "Custom":
                self.paper_size_var.set("Custom")
        except ValueError:
            pass

if __name__ == "__main__":
    root = tk.Tk()
    app = HandwritingGUI(root)
    root.mainloop()
