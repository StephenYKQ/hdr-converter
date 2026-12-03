# UI design reference

The application adapts IBM Carbon's Gray 100 dark theme, small control scale,
checkbox spacing and tabular presentation to Tk. It does not bundle Carbon's
web implementation or claim pixel-identical rendering.

- Background #161616; field #262626; primary #0f62fe; text #f4f4f4.
- Secondary buttons #393939, compact equal widths, restrained 2px corners.
- Checkbox glyph 16px, 8px reserved trailing space, vertically centered label.
- File table with Name, Resolution, Size; alternating neutral rows, blue selection.
- TIFF/Pillow header inspection avoids pixel decoding for ordinary metadata reads.

References consulted:
https://www.carbondesignsystem.com/building-blocks/foundations/color/tokens
https://www.carbondesignsystem.com/building-blocks/core/components/checkbox/specifications
https://carbondesignsystem.com/components/button/usage/
https://www.carbondesignsystem.com/building-blocks/core/components/data-table/specifications
