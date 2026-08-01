# Saab EPC UMF & Hotspot Extractor

Automated image converter and hotspot coordinate extractor for the **Saab Electronic Parts Catalog (EPC)**.

This utility scans the Saab EPC image database, extracts embedded TIFF graphics from proprietary UMF container files, converts them to PNG, parses EMF vector metadata to obtain logical bounding boxes, decodes hotspot coordinates (clickable part reference boxes), and exports everything to both a unified JSON mapping and a SQL import dump script.

---

## How It Works

A Saab EPC `.UMF` file is a proprietary container that packs:
1. **EMF Vector Data**: Contains the metadata for drawing lines, curves, and most importantly, coordinate anchors for clickable parts (hotspots).
2. **TIFF Raster Image**: A high-resolution scan or rendering of the exploded parts view.

This tool performs a double extraction process:
- **Image Conversion**: It scans the UMF file binary for TIFF headers (`II*\x00` or `MM\x00*`), extracts the TIFF stream, and converts it to a standard `.png` file using ImageMagick.
- **Coordinate Parsing**: It parses the EMF structure to extract the logical boundaries (`rclFrame` rectangle in the `EMR_HEADER`) and scans the binary for hotspot records (`\x68\x00\x01\x00\x00\x00\x00\x00`). The coordinates are normalized and scaled using the logical dimensions.

---

## Catalog Filtering (Optional)

By default, the tool converts and extracts coordinates for **every single** `.UMF` file found in the source directory (a full raw extraction).

If you want the generated outputs to link the diagrams to their respective catalog sections, you must provide a `section.csv` mapping file (containing `IMAGE_NO`, `SECTION_NO`, `GROUP_NO`, and `CATALOGUE_NO` columns). When provided, the tool will filter the extraction and append SQL `UPDATE` statements to `epc_hotspots.sql` to automatically link the images to their sections in the target database. Without it, the tool will extract the images as a flat list with no catalog context.

---

## Technical Highlights

- **EMF Logical Bounds Parsing**: Automatically calculates relative coordinate ratios by reading the `rclFrame` from the EMF header.
- **SQL Dump Generation**: Outputs `epc_hotspots.sql` with schema declarations and batched `INSERT OR REPLACE` statements for clean database integration.

---

## Prerequisites

- **Python**: Python 3.6 or newer.
- **ImageMagick**: Must be installed on your system and available in the system PATH (`convert` and `identify` commands).
- **Saab EPC Source Files**: 
  1. Install Saab EPC on a Windows system.
  2. Copy the `EPC` directory (specifically the `EPC/Images` subdirectory) from the Windows installation to your working directory.

---

## Quick Start

1. Copy the `EPC` folder from your Windows installation into this repository.
2. Run the extraction:
   ```bash
   ./run.sh
   ```
   *Or execute the Python script directly:*
   ```bash
   python3 extract.py --epc-dir ./EPC --out-dir ./Output
   ```

### Command Line Options

```text
usage: extract.py [-h] [-e EPC_DIR] [-o OUT_DIR] [-f FILE]
                  [--section-csv SECTION_CSV]

options:
  -h, --help            show this help message and exit
  -e EPC_DIR, --epc-dir EPC_DIR
                        Path to the source EPC directory (default: ./EPC)
  -o OUT_DIR, --out-dir OUT_DIR
                        Path to the output directory (default: ./Output)
  -f FILE, --file FILE  Process a single UMF file for debugging/testing
  --section-csv SECTION_CSV
                        Path to section.csv for mapping filtering (optional)
```

---

## Output Structure

Upon execution, the tool generates an `Output/` directory with the following layout:

```text
Output/
├── coordinates.json        # Compiled JSON mapping of images and normalized hotspots
├── epc_hotspots.sql        # SQLite import script with tables and hotspot inserts
└── images/
    ├── C2256.png           # Converted exploded view diagram
    ├── C2257.png
    └── ...
```

### JSON Coordinate Example
```json
{
  "C2256": {
    "width": 3200,
    "height": 2400,
    "hotspots": [
      {
        "position": "1",
        "x": 12.3456,
        "y": 45.6789,
        "w": 2.3456,
        "h": 1.2345
      }
    ]
  }
}
```

---

## Credits & Pair-Programming

Co-developed using AI Pair-Programming (**Antigravity / Google DeepMind AI**).

Built for the international Saab community — [saabiste.net](https://saabiste.net).

---

## License

MIT License. Free for open-source use and community maintenance.
