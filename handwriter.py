import os
import sys
import random
import math
import unicodedata
from PIL import Image, ImageDraw, ImageFont, ImageChops
from typing import List, Tuple, Optional
import config

class HandwritingGenerator:
    def __init__(
        self,
        font_paths: List[str],
        base_font_size: float = config.BASE_FONT_SIZE,
        canvas_size: Tuple[int, int] = config.CANVAS_SIZE,
        dpi: int = config.DPI,
        margins: Tuple[float, float, float, float] = config.MARGINS,
        line_spacing: float = config.LINE_SPACING,
        variance: dict = config.VARIANCE,
        glyph_mode: str = "font_only",
    ):
        self.font_paths = font_paths
        self.base_font_size = int(base_font_size * dpi / 72)
        self.canvas_size = canvas_size
        self.dpi = dpi
        self.margins = margins
        
        # Configuration for variance
        self.config = variance
        self.line_spacing = line_spacing
        if glyph_mode not in {"glyph_only", "font_only", "both"}:
            raise ValueError("glyph_mode must be glyph_only, font_only, or both")
        self.glyph_mode = glyph_mode
        self.fallback_font_path = self._get_system_font_path()
        self._glyph_font_cache = {}
        self._font_support_cache = {}
        self._alternate_cache = {}
        self._rendered_glyph_cache = {}

    def _get_system_font_path(self) -> str:
        if sys.platform == "win32": return "C:\\Windows\\Fonts\\arial.ttf"
        elif sys.platform == "darwin": return "/Library/Fonts/Arial.ttf"
        for path in (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/TTF/DejaVuSans.ttf",
        ):
            if os.path.exists(path):
                return path
        return "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

    def _font_supports_character(self, font_path: str, char: str) -> bool:
        cache_key = (font_path, char)
        if cache_key not in self._font_support_cache:
            try:
                from fontTools.ttLib import TTFont
                font = TTFont(font_path, lazy=True)
                supported = ord(char) in (font.getBestCmap() or {})
                font.close()
            except ImportError:
                try:
                    font = ImageFont.truetype(font_path, max(10, self.base_font_size))
                    glyph = font.getmask(char)
                    missing = font.getmask("\U0010ffff")
                    supported = font.getbbox(char) is not None and not (
                        glyph.size == missing.size
                        and bytes(glyph) == bytes(missing)
                    )
                except (OSError, ValueError):
                    supported = False
            except Exception:
                supported = False
            self._font_support_cache[cache_key] = supported
        return self._font_support_cache[cache_key]

    def _get_random_font(
        self, char: Optional[str] = None, mode: Optional[str] = None
    ) -> ImageFont.FreeTypeFont:
        mode = mode or self.glyph_mode
        if char is None:
            candidates = self.font_paths
        elif mode == "glyph_only":
            candidates = [
                path for path in self.font_paths
                if self._font_supports_character(path, char)
            ][:1]
            if not candidates and self._font_supports_character(self.fallback_font_path, char):
                candidates = [self.fallback_font_path]
        else:
            if char not in self._glyph_font_cache:
                self._glyph_font_cache[char] = [
                    path for path in self.font_paths
                    if self._font_supports_character(path, char)
                ]
            candidates = self._glyph_font_cache[char]
            if not candidates and self._font_supports_character(self.fallback_font_path, char):
                candidates = [self.fallback_font_path]
        if not candidates:
            candidates = [self.fallback_font_path]
        font_path = random.choice(candidates)
        size = int(self.base_font_size + random.gauss(0, self.config['font_size_sigma']))
        return ImageFont.truetype(font_path, max(10, size))

    @staticmethod
    def _alternate_feature_tags():
        return {"salt", "aalt"} | {f"ss{index:02d}" for index in range(1, 21)}

    def _get_alternate_glyph_ids(self, font_path: str, char: str) -> List[int]:
        key = (font_path, char)
        if key in self._alternate_cache:
            return self._alternate_cache[key]
        alternates = []
        font = None
        try:
            from fontTools.ttLib import TTFont

            font = TTFont(font_path, lazy=True)
            glyph_name = (font.getBestCmap() or {}).get(ord(char))
            gsub = font.get("GSUB")
            if (glyph_name and gsub and gsub.table.FeatureList
                    and gsub.table.LookupList):
                table = gsub.table
                feature_indices = set()
                for feature_record in table.FeatureList.FeatureRecord:
                    if feature_record.FeatureTag in self._alternate_feature_tags():
                        feature_indices.update(
                            feature_record.Feature.LookupListIndex
                        )
                lookup_list = table.LookupList.Lookup
                for lookup_index in sorted(feature_indices):
                    lookup = lookup_list[lookup_index]
                    for subtable in lookup.SubTable:
                        replacements = []
                        lookup_type = lookup.LookupType
                        if lookup_type == 7:
                            lookup_type = subtable.ExtensionLookupType
                            subtable = subtable.ExtSubTable
                        if lookup_type == 3:
                            coverage = getattr(subtable, "Coverage", None)
                            sets = getattr(subtable, "AlternateSet", None) or []
                            if coverage and glyph_name in coverage.glyphs:
                                glyph_index = coverage.glyphs.index(glyph_name)
                                replacements = list(sets[glyph_index].Variant)
                        elif lookup_type == 1:
                            replacements = [
                                subtable.mapping[glyph_name]
                            ] if glyph_name in subtable.mapping else []
                        alternates.extend(
                            font.getGlyphID(name)
                            for name in replacements if name != glyph_name
                        )
        except Exception:
            alternates = []
        finally:
            if font is not None:
                try:
                    font.close()
                except Exception:
                    pass
        self._alternate_cache[key] = list(dict.fromkeys(alternates))
        return self._alternate_cache[key]

    def _render_alternate_glyph(self, font_path: str, glyph_id: int, size: int):
        key = (font_path, glyph_id, size)
        if key in self._rendered_glyph_cache:
            image, bbox, advance = self._rendered_glyph_cache[key]
            return image.copy(), bbox, advance
        try:
            import freetype

            face = freetype.Face(font_path)
            face.set_pixel_sizes(0, size)
            face.load_glyph(glyph_id, freetype.FT_LOAD_RENDER)
            slot = face.glyph
            bitmap = slot.bitmap
            width, height, pitch = bitmap.width, bitmap.rows, bitmap.pitch
            rows = [
                bytes(bitmap.buffer[row * pitch:row * pitch + width])
                for row in range(height)
            ]
            mask = Image.frombytes("L", (width, height), b"".join(rows))
            bbox = (
                slot.bitmap_left,
                -slot.bitmap_top,
                slot.bitmap_left + width,
                -slot.bitmap_top + height,
            )
            advance = slot.advance.x / 64
        except Exception:
            return None
        self._rendered_glyph_cache[key] = (mask.copy(), bbox, advance)
        return mask, bbox, advance

    def create_lined_paper(self) -> Image.Image:
        """Generates a blank white background for printing on lined paper."""
        # Return pure white so only text is printed. 
        # Since we use Multiply blend mode, white (255,255,255) becomes transparent.
        return Image.new('RGB', self.canvas_size, (255, 255, 255))

    def _apply_multiply_blend(self, background: Image.Image, overlay: Image.Image) -> Image.Image:
        """
        Blends the overlay onto the background using Multiply mode.
        Overlay should be white where transparent, and colored where ink is.
        """
        # Ensure images match
        if background.size != overlay.size:
            overlay = overlay.resize(background.size)
        return ImageChops.multiply(background, overlay)

    def _extract_text_from_docx(self, path: str) -> str:
        try:
            import docx
        except ImportError:
            raise ImportError("Please install python-docx to use .docx files: pip install python-docx")
            
        doc = docx.Document(path)
        full_text = []
        counters = {} # (numId, ilvl) -> count
        
        try:
            numbering_part = doc.part.numbering_part
            ct_numbering = numbering_part.numbering_definitions._numbering
        except:
            ct_numbering = None

        for para in doc.paragraphs:
            text = para.text
            if para._element.pPr is not None and para._element.pPr.numPr is not None:
                try:
                    numPr = para._element.pPr.numPr
                    val_numId = numPr.numId.val
                    val_ilvl = numPr.ilvl.val if numPr.ilvl is not None else 0
                    
                    is_bullet = False
                    if ct_numbering is not None:
                        try:
                            num = ct_numbering.num_having_numId(val_numId)
                            abstractNum = ct_numbering.abstractNum_having_abstractNumId(num.abstractNumId.val)
                            if abstractNum.get_lvl(val_ilvl).numFmt.val == 'bullet':
                                is_bullet = True
                        except: pass
                    
                    indent = "    " * val_ilvl
                    if is_bullet:
                        text = f"{indent}• {text}"
                    else:
                        key = (val_numId, val_ilvl)
                        counters[key] = counters.get(key, 0) + 1
                        text = f"{indent}{counters[key]}. {text}"
                except: pass
            full_text.append(text)
        return "\n".join(full_text)

    def _extract_text_from_pdf(self, path: str) -> str:
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ImportError("Please install pypdf to use .pdf files: pip install pypdf")

        reader = PdfReader(path)
        full_text = []
        for page in reader.pages:
            try:
                # Layout mode lets pypdf reconstruct spaces between adjacent
                # text fragments; visitor callbacks do not reliably include
                # those spaces.
                text = page.extract_text(extraction_mode="layout")
            except TypeError:
                # extraction_mode is not available in older supported pypdf
                # versions. Their default extraction still supplies its own
                # spacing, which we preserve while reflowing its rows.
                text = page.extract_text()
            if text:
                full_text.append(self._reflow_pdf_text(text))
        return "\n\n".join(full_text)

    @staticmethod
    def _reflow_pdf_text(text: str) -> str:
        """Preserve layout rows and paragraph breaks from PDF extraction."""
        rows = []
        blank_rows = 0
        for line in text.splitlines():
            stripped = line.strip()
            if stripped:
                rows.append(stripped)
                blank_rows = 0
            elif rows and blank_rows == 0:
                rows.append("")
                blank_rows += 1
        return "\n".join(rows)

    @staticmethod
    def _normalize_unicode_text(text: str) -> str:
        """Normalize canonically equivalent input while preserving Unicode characters."""
        return unicodedata.normalize("NFC", text)

    def convert_file_to_pdf(self, input_txt_path: str, output_pdf_path: str, background_image: Optional[Image.Image] = None):
        """
        Reads a text file and converts it to a handwritten PDF.
        """
        if input_txt_path.lower().endswith('.docx'):
            text = self._extract_text_from_docx(input_txt_path)
        elif input_txt_path.lower().endswith('.pdf'):
            text = self._extract_text_from_pdf(input_txt_path)
        else:
            with open(input_txt_path, 'r', encoding='utf-8') as f:
                text = f.read()
        text = self._normalize_unicode_text(text)

        # Layout constants
        # Convert margins from inches to pixels
        margin_left = int(self.margins[0] * self.dpi)
        margin_top = int(self.margins[1] * self.dpi)
        margin_right = self.canvas_size[0] - int(self.margins[2] * self.dpi)
        margin_bottom = self.canvas_size[1] - int(self.margins[3] * self.dpi)
        
        # Calculate font metrics to align text properly within margins
        # We want the top of the text to start at margin_top, not the baseline.
        layout_font_path = self.font_paths[0] if self.font_paths else self.fallback_font_path
        temp_font = ImageFont.truetype(layout_font_path, self.base_font_size)
        ascent, descent = temp_font.getmetrics()
        
        line_height = int(self.base_font_size * self.line_spacing)
        start_y = margin_top + ascent
        
        # State variables
        pages = []
        
        # Prepare first page layers
        # We draw on a 'white' layer to use Multiply blending later
        current_bg = background_image.copy() if background_image else self.create_lined_paper()
        current_overlay = Image.new('RGB', self.canvas_size, (255, 255, 255))
        draw = ImageDraw.Draw(current_overlay)
        
        cursor_x = margin_left
        cursor_y = start_y
        
        # Split by paragraphs to handle newlines explicitly
        paragraphs = text.split('\n')
        
        for paragraph in paragraphs:
            words = paragraph.split(' ')
            
            # If empty paragraph (double newline), just move down
            if not words or (len(words) == 1 and words[0] == ''):
                cursor_y += line_height
                cursor_x = margin_left + random.gauss(0, self.config['line_indent_sigma'])
                if cursor_y + descent + 10 > margin_bottom:
                    # Finalize page
                    final_page = self._apply_multiply_blend(current_bg, current_overlay)
                    pages.append(final_page)
                    # Reset for new page
                    current_bg = background_image.copy() if background_image else self.create_lined_paper()
                    current_overlay = Image.new('RGB', self.canvas_size, (255, 255, 255))
                    draw = ImageDraw.Draw(current_overlay)
                    cursor_y = start_y
                continue

            for word in words:
                # Measure word to check wrapping
                word_width = draw.textlength(word, font=temp_font)
                
                if cursor_x + word_width > margin_right:
                    # New Line
                    cursor_x = margin_left + random.gauss(0, self.config['line_indent_sigma'])
                    cursor_y += line_height
                    
                    # Check Page Break
                    if cursor_y + descent + 10 > margin_bottom:
                        final_page = self._apply_multiply_blend(current_bg, current_overlay)
                        pages.append(final_page)
                        
                        current_bg = background_image.copy() if background_image else self.create_lined_paper()
                        current_overlay = Image.new('RGB', self.canvas_size, (255, 255, 255))
                        draw = ImageDraw.Draw(current_overlay)
                        cursor_y = start_y

                # Calculate Word-level vertical offset (Word Jitter)
                word_y_offset = random.gauss(0, self.config['word_vertical_jitter'])

                # Render characters
                for i, char in enumerate(word):
                    font = self._get_random_font(char, self.glyph_mode)
                    font_path = getattr(font, "path", self.font_paths[0] if self.font_paths else "")
                    alternate_ids = (
                        self._get_alternate_glyph_ids(font_path, char)
                        if self.glyph_mode in {"glyph_only", "both"} and font_path
                        else []
                    )
                    alternate = None
                    if alternate_ids:
                        alternate = self._render_alternate_glyph(
                            font_path, random.choice(alternate_ids), font.size
                        )
                    
                    # Create high-res char image for rotation
                    # Use anchor='ls' (Left, Baseline) to ensure correct vertical alignment
                    # for characters with descenders (p, y, g, j, q)
                    if alternate:
                        glyph_mask, bbox, advance = alternate
                    else:
                        bbox = font.getbbox(char, anchor='ls')
                        advance = font.getlength(char)
                    if not bbox:
                        # Fallback to system font for special characters (enye, currency, etc.)
                        font = ImageFont.truetype(self.fallback_font_path, self.base_font_size)
                        bbox = font.getbbox(char, anchor='ls')
                        advance = font.getlength(char)
                        if not bbox:
                            bbox = (0,0,10,10)
                    
                    # Visual dimensions
                    vis_w = bbox[2] - bbox[0]
                    vis_h = bbox[3] - bbox[1]
                    
                    # Center of the bounding box relative to the baseline (0,0)
                    bbox_center_x = (bbox[0] + bbox[2]) / 2
                    bbox_center_y = (bbox[1] + bbox[3]) / 2
                    
                    # Advance width (typographic width)
                    # Canvas for single char (white background for multiply blend)
                    img_w, img_h = int(vis_w * 3 + 50), int(vis_h * 3 + 50)
                    char_layer = Image.new('RGBA', (img_w, img_h), (255, 255, 255, 0))
                    char_draw = ImageDraw.Draw(char_layer)
                    
                    # Ink Color Simulation
                    pressure = random.randint(*self.config['ink_pressure_range'])
                    ink_color = (20 + pressure, 20 + pressure, 60 + pressure, 255)
                    
                    # Draw char centered in the temp image
                    # We align the visual center of the glyph to the image center
                    # We use anchor='ls' so (0,0) is the baseline
                    draw_x = img_w / 2 - bbox_center_x
                    draw_y = img_h / 2 - bbox_center_y
                    if alternate:
                        char_draw.bitmap(
                            (draw_x + bbox[0], draw_y + bbox[1]),
                            glyph_mask,
                            fill=ink_color,
                        )
                    else:
                        char_draw.text((draw_x, draw_y), char, font=font, fill=ink_color, anchor='ls')
                    
                    # Rotate
                    angle = random.gauss(0, self.config['rotation_sigma'])
                    rotated_char = char_layer.rotate(angle, resample=Image.BICUBIC)
                    
                    # Calculate Line Drift
                    drift_offset = math.sin(cursor_x * self.config['line_drift_frequency']) * self.config['line_drift_amplitude']
                    
                    # Calculate final position
                    char_jitter = random.gauss(0, self.config['char_vertical_jitter'])
                    
                    # Target Y is the baseline position on the main canvas
                    target_y = cursor_y + word_y_offset + drift_offset + char_jitter
                    
                    # Calculate paste coordinates
                    # We align the baseline of the rotated image to target_y
                    dest_x = int(cursor_x + bbox_center_x - img_w / 2)
                    dest_y = int(target_y + bbox_center_y - img_h / 2)
                    
                    # Paste onto the white overlay
                    # Use the alpha channel as a mask to ensure we only paste the ink
                    # and not the bounding box, preventing overlap issues.
                    current_overlay.paste(rotated_char, (dest_x, dest_y), mask=rotated_char)

                    # Advance cursor
                    spacing_jitter = random.gauss(0, self.config['letter_spacing_sigma'])
                    
                    min_advance = advance * self.config['min_letter_space_scale']
                    max_advance = advance * self.config['max_letter_space_scale']
                    
                    final_advance = max(min_advance, min(advance + spacing_jitter, max_advance))
                    cursor_x += final_advance
                
                # Space after word
                space_width = draw.textlength(" ", font=temp_font)
                space_jitter = random.gauss(0, self.config['word_spacing_sigma'])
                
                min_space = space_width * self.config['min_word_space_scale']
                max_space = space_width * self.config['max_word_space_scale']
                
                final_space = max(min_space, min(space_width + space_jitter, max_space))
                cursor_x += final_space
            
            # New line after paragraph
            cursor_x = margin_left + random.gauss(0, self.config['line_indent_sigma'])
            cursor_y += line_height

            # Check Page Break after paragraph
            if cursor_y + descent + 10 > margin_bottom:
                final_page = self._apply_multiply_blend(current_bg, current_overlay)
                pages.append(final_page)
                
                current_bg = background_image.copy() if background_image else self.create_lined_paper()
                current_overlay = Image.new('RGB', self.canvas_size, (255, 255, 255))
                draw = ImageDraw.Draw(current_overlay)
                cursor_y = start_y

        # Finalize last page
        final_page = self._apply_multiply_blend(current_bg, current_overlay)
        pages.append(final_page)
        
        # Save to PDF
        if pages:
            pages[0].save(
                output_pdf_path, 
                "PDF", 
                resolution=float(self.dpi), 
                save_all=True, 
                append_images=pages[1:]
            )
            print(f"PDF generated: {output_pdf_path} ({len(pages)} pages)")

# --- Usage ---
if __name__ == "__main__":
#     # 1. Create a dummy text file for testing
#     sample_text = """This is a realistic handwriting generator.
    
# It simulates human imperfections by varying the baseline using a sine wave, so the text drifts up and down slightly. It also jitters individual words vertically.

# The ink is applied using a "Multiply" blend mode. This means the ink color interacts with the paper texture underneath, rather than just floating on top.

# It supports automatic pagination. If the text gets too long, it will automatically create a new page and continue writing there. Finally, it exports everything into a single PDF file."""
    
#     with open("input_notes.txt", "w") as f:
#         f.write(sample_text)

    # 2. Setup Fonts
    # Place your .ttf files in the fonts folder beside this script.
    # We will automatically find them.
    font_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
    fonts = [
        os.path.join(font_dir, name)
        for name in (os.listdir(font_dir) if os.path.isdir(font_dir) else [])
        if name.lower().endswith(".ttf")
    ]
    
    if not fonts:
        # Fallback if no custom fonts found
        import sys
        if sys.platform == "win32": fonts = ["C:\\Windows\\Fonts\\arial.ttf"]
        elif sys.platform == "darwin": fonts = ["/Library/Fonts/Arial.ttf"]
        else: fonts = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
        print("No .ttf files found in fonts directory. Using system font.")
    else:
        print(f"Using custom fonts: {fonts}")

    generator = HandwritingGenerator(
        font_paths=fonts, 
    )
    
    # Optional: Load a real paper texture
    # paper = Image.open("my_scanned_paper.jpg")
    # generator.convert_file_to_pdf("input_notes.txt", "output.pdf", background_image=paper)
    
    # Use generated paper
    generator.convert_file_to_pdf("input_notes.docx", "output.pdf")
