# Canvas and PDF Output Settings
CANVAS_SIZE = (2480, 3508)  # A4 at 300 DPI
PAPER_SIZES = {
    'A4': (2480, 3508),
    'A5': (1748, 2480)
}
DPI = 300
MARGINS = (0.5, 0.25, 0.5, 0.25)  # Left, Top, Right, Bottom (inches)
BASE_FONT_SIZE = 13.5
LINE_SPACING = 1.3  # Spacing between lines (multiplier of font size)

# Handwriting Variance Settings
VARIANCE = {
    'letter_spacing_sigma': 1,      # Variance in space between letters
    'word_spacing_sigma': 15,       # Variance in space between words
    'line_indent_sigma': 5,         # Variance in indentation per line
    'font_size_sigma': 2,           # Variance in character size
    'rotation_sigma': 1.5,          # Variance in angle (degrees)
    'word_vertical_jitter': 2,      # Words floating up/down relative to line
    'char_vertical_jitter': 1,      # Individual chars floating
    'line_drift_amplitude': 2,      # How much the whole line waves up/down
    'line_drift_frequency': 0.002,  # How frequent the wave is
    'ink_pressure_range': (0, 60),  # 0=Darkest, 255=White (Simulates opacity in Multiply mode)
    'min_word_space_scale': 1,      # Minimum space between words (multiplier of standard space)
    'max_word_space_scale': 1.5,    # Maximum space between words (multiplier of standard space)
    'min_letter_space_scale': 1,    # Minimum space between letters (multiplier of standard advance)
    'max_letter_space_scale': 1.25  # Maximum space between letters (multiplier of standard advance)
}
