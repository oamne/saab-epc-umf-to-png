#!/usr/bin/env python3
"""
Saab EPC UMF & Hotspot Extractor
Consolidates image extraction and vector hotspot coordinate parsing.

Built with AI Pair-Programming (Antigravity / Google DeepMind AI).
Inspired by the Saab community - saabiste.net

Source: https://github.com/oamne/saab-epc-umf-to-png
"""

import os
import sys
import argparse
import re
import struct
import subprocess
import json
import csv
from collections import defaultdict


def get_logical_dims_from_emf(file_data):
    """
    Locates the EMR_HEADER record in the EMF metadata and extracts the
    logical bounds (rclFrame) to get the design dimensions of the metafile.
    """
    try:
        # EMF signature marker: ' EMF' (0x464D4520)
        signature_marker = b' EMF'
        signature_offset = file_data.rfind(signature_marker)

        if signature_offset != -1:
            header_start_offset = signature_offset - 40
            
            # The rclFrame bounding box starts at offset 24 from the header start
            bounds_offset = header_start_offset + 24

            if header_start_offset >= 0 and len(file_data) >= bounds_offset + 16:
                left, top, right, bottom = struct.unpack_from("<llll", file_data, bounds_offset)
                
                # Verify order to detect corrupted headers
                width = right - left
                height = bottom - top
                
                if width > 0 and height > 0:
                    return float(width), float(height)
    except (struct.error, IndexError):
        return None, None
    
    return None, None


def parse_hotspots_from_data(data, logical_width, logical_height):
    """
    Parses hotspots from UMF file data by matching the hotspot binary record marker
    and scaling coordinate offsets against EMF logical dimensions.
    """
    hotspot_record_marker = b'\x68\x00\x01\x00\x00\x00\x00\x00'
    hotspots_list = []

    for match in re.finditer(re.escape(hotspot_record_marker), data):
        record_start = match.start()
        
        try:
            # Coordinate offsets are 12 bytes after the record marker start
            coords_offset = record_start + 12
            if len(data) < coords_offset + 16:
                continue

            y_raw, x_raw, h_raw, w_raw = struct.unpack_from("<IIII", data, coords_offset)

            # Metadata block detailing text label starts 16 + 72 bytes after coordinates
            size_offset = coords_offset + 16 + 72
            if len(data) < size_offset + 4:
                continue

            variable_data_size = struct.unpack_from("<I", data, size_offset)[0]
            variable_data_offset = size_offset + 4
            if len(data) < variable_data_offset + variable_data_size:
                continue
            
            variable_data_block = data[variable_data_offset : variable_data_offset + variable_data_size]
            
            # The label is the third null-terminated segment in the variable metadata
            parts = variable_data_block.split(b'\x00')
            if len(parts) > 2:
                label = parts[2].decode('ascii', errors='ignore').strip()
                if label:
                    # Normalize hotspot coordinates (scaled by 10) relative to logical size
                    hotspots_list.append({
                        "position": label,
                        "x": round((x_raw * 10) / logical_width, 4),
                        "y": round((y_raw * 10) / logical_height, 4),
                        "w": round((w_raw * 10) / logical_width, 4),
                        "h": round((h_raw * 10) / logical_height, 4),
                    })

        except (struct.error, IndexError, UnicodeDecodeError) as e:
            print(f"  - Warning: Failed parsing hotspot at offset {record_start}: {e}")
            continue
            
    return hotspots_list


def extract_tiff_from_umf(umf_path, tiff_path):
    """
    Extracts raw TIFF data from UMF file by scanning for Intel/Motorola TIFF headers.
    """
    try:
        with open(umf_path, "rb") as f:
            data = f.read()

        # Find TIFF signatures: Intel little-endian (II*\x00) or Motorola big-endian (MM\x00*)
        idx_le = data.find(b'II\x2a\x00')
        idx_be = data.find(b'MM\x00\x2a')

        offsets = [o for o in (idx_le, idx_be) if o != -1]
        if not offsets:
            return False

        offset = min(offsets)
        with open(tiff_path, "wb") as f_out:
            f_out.write(data[offset:])
        return True
    except Exception as e:
        print(f"  - Error extracting TIFF from {umf_path}: {e}")
        return False


def get_image_size(png_path):
    """
    Obtains the physical dimensions (width, height) of the PNG file via ImageMagick.
    """
    try:
        r = subprocess.run(
            ["identify", "-format", "%w %h", png_path],
            capture_output=True, text=True, check=True
        )
        w, h = r.stdout.split()
        return int(w), int(h)
    except (subprocess.CalledProcessError, ValueError, FileNotFoundError) as e:
        print(f"  - Warning: Failed to retrieve size for {png_path}: {e}")
        return None, None


def main():
    parser = argparse.ArgumentParser(description="Saab EPC UMF Image & Hotspot Extractor")
    parser.add_argument("-e", "--epc-dir", default="./EPC", help="Path to source EPC directory (default: ./EPC)")
    parser.add_argument("-o", "--out-dir", default="./Output", help="Path to output directory (default: ./Output)")
    parser.add_argument("-f", "--file", help="Process a single UMF file for debugging/testing")
    parser.add_argument("--section-csv", help="Path to section.csv mapping (optional, falls back to Output/section.csv)")

    args = parser.parse_args()

    epc_dir = os.path.abspath(args.epc_dir)
    out_dir = os.path.abspath(args.out_dir)
    img_dir = os.path.join(epc_dir, "Images")

    # Verify input directory
    if not os.path.exists(img_dir):
        print(f"Error: Images directory '{img_dir}' not found.")
        print("Please ensure the EPC folder is copied correctly and specify its location using --epc-dir.")
        sys.exit(1)

    # Initialize output folders
    png_dir = os.path.join(out_dir, "images")
    tmp_dir = os.path.join(out_dir, "tmp")
    os.makedirs(png_dir, exist_ok=True)
    os.makedirs(tmp_dir, exist_ok=True)

    single_file_arg = args.file
    files_to_process = []

    # Handle single file processing vs full directory scan
    if single_file_arg:
        base_target = os.path.basename(single_file_arg)
        print(f"--- Debug Mode: Single File [{base_target}] ---")
        
        found_path = None
        for root, _, f_list in os.walk(img_dir):
            for name in f_list:
                if name.lower() == base_target.lower():
                    found_path = os.path.join(root, name)
                    break
            if found_path:
                break
        
        if found_path:
            files_to_process.append(found_path)
        else:
            print(f"Error: File '{base_target}' not found under '{img_dir}'")
            sys.exit(1)
    else:
        print("--- Scanning EPC Images Directory ---")
        for root, _, f_list in os.walk(img_dir):
            for name in f_list:
                if name.lower().endswith(".umf"):
                    files_to_process.append(os.path.join(root, name))

    if not files_to_process:
        print("No UMF files found to process.")
        sys.exit(0)

    # Determine paths for section.csv mapping
    section_csv_paths = []
    if args.section_csv:
        section_csv_paths.append(os.path.abspath(args.section_csv))
    else:
        section_csv_paths.append(os.path.join(out_dir, "section.csv"))
        section_csv_paths.append(os.path.join(tmp_dir, "section.csv"))

    # Load section.csv to map image UIDs to active catalog sections
    image_uid_to_sections_map = defaultdict(list)
    loaded_csv_path = None
    for csv_path in section_csv_paths:
        if os.path.exists(csv_path):
            loaded_csv_path = csv_path
            break

    if loaded_csv_path:
        print(f"Loading section mapping from '{loaded_csv_path}'...")
        try:
            with open(loaded_csv_path, newline='', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    image_uid = row.get('IMAGE_NO', '').strip('"').strip()
                    section_no = row.get('SECTION_NO', '').strip()
                    group_no = row.get('GROUP_NO', '').strip()
                    catalogue_no_str = row.get('CATALOGUE_NO', '').strip()
                    
                    if image_uid and section_no:
                        model_nos = [mn.strip() for mn in catalogue_no_str.split('|') if mn.strip()]
                        image_uid_to_sections_map[image_uid].append({
                            "section_no": section_no,
                            "group_no": group_no,
                            "model_nos": model_nos
                        })
            print(f"Mapped {len(image_uid_to_sections_map)} image UIDs.")
        except Exception as e:
            print(f"Warning: Failed to read section mapping CSV: {e}")
    else:
        print("Warning: section.csv not found. Extracting all found files without catalog filtering.")

    print(f"Processing {len(files_to_process)} UMF file(s)...")
    out_json = {}

    for idx, f_path in enumerate(files_to_process):
        base_name_with_ext = os.path.basename(f_path)
        image_uid = os.path.splitext(base_name_with_ext)[0]
        
        # Filter images if mapping is available (do not skip in debug mode)
        if image_uid_to_sections_map and (image_uid not in image_uid_to_sections_map) and not single_file_arg:
            continue

        print(f"  - Extracting {image_uid}...")
        
        # Paths for extraction
        temp_tif = os.path.join(tmp_dir, f"{image_uid}.tif")
        dest_png = os.path.join(png_dir, f"{image_uid}.png")

        # 1. Extract TIFF raw payload
        if not extract_tiff_from_umf(f_path, temp_tif):
            print(f"    - Skipped: No TIFF header signature found in {image_uid}")
            continue

        # 2. Convert to PNG using ImageMagick
        try:
            subprocess.run(["convert", temp_tif, dest_png], check=True, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            print(f"    - Warning: ImageMagick conversion failed for {image_uid}")
            if os.path.exists(temp_tif):
                os.unlink(temp_tif)
            continue

        # 3. Read converted PNG size details
        w, h = get_image_size(dest_png)
        if os.path.exists(temp_tif):
            os.unlink(temp_tif)

        if not w or not h:
            print(f"    - Warning: Could not detect dimensions for {image_uid}")
            continue

        # 4. Parse EMF/Hotspot metadata
        try:
            with open(f_path, "rb") as f:
                file_data = f.read()

            logical_w, logical_h = get_logical_dims_from_emf(file_data)
            
            # Fallback to magic ratio heuristic if EMF layout is missing
            if not logical_w or not logical_h:
                if single_file_arg:
                    print("    - Warning: EMF logical headers missing. Applying Magic Ratio fallback.")
                MAGIC_RATIO = 3.14
                logical_w = w * MAGIC_RATIO
                logical_h = h * MAGIC_RATIO

            hs = parse_hotspots_from_data(file_data, logical_w, logical_h)

            entry = {
                "width": w,
                "height": h,
                "hotspots": hs
            }
            
            if image_uid_to_sections_map:
                sections_list = []
                for item in image_uid_to_sections_map.get(image_uid, []):
                    sections_list.append(item["section_no"])
                entry["sections"] = sorted(list(set(sections_list)))

            out_json[image_uid] = entry

            if hs and single_file_arg:
                print(f"    - Parsed {len(hs)} hotspots (Logical W: {logical_w:.1f}, H: {logical_h:.1f})")

        except Exception as e:
            print(f"    - Error parsing metadata for {image_uid}: {e}")

        # Periodic progress updates
        if not single_file_arg and (idx + 1) % 200 == 0:
            print(f"Progress: {idx + 1} / {len(files_to_process)} completed")

    # Clean up empty temp directory
    try:
        os.rmdir(tmp_dir)
    except OSError:
        pass

    # Sort hotspot locations numerically/alphabetically for consistency
    for uid in out_json:
        if "hotspots" in out_json[uid] and out_json[uid]["hotspots"]:
            out_json[uid]["hotspots"].sort(
                key=lambda p: (int(re.sub(r'\D', '', p['position']) or 0), p['position'])
            )

    # Write coordinates to JSON file
    json_output_path = os.path.join(out_dir, "coordinates.json")
    with open(json_output_path, "w", encoding="utf-8") as f:
        json.dump(out_json, f, indent=2, sort_keys=True)
    print(f"Saved coordinates JSON to '{json_output_path}'")

    # Write coordinates to SQL dump file
    sql_output_path = os.path.join(out_dir, "epc_hotspots.sql")
    try:
        with open(sql_output_path, "w", encoding="utf-8") as sf:
            sf.write("-- Saab EPC Hotspots and Image Details SQL Import Dump\n")
            sf.write("-- Generated dynamically by saab-umf-extractor\n\n")
            sf.write("PRAGMA foreign_keys = ON;\n\n")
            sf.write("CREATE TABLE IF NOT EXISTS image_details (\n")
            sf.write("    image_uid TEXT PRIMARY KEY,\n")
            sf.write("    width INTEGER,\n")
            sf.write("    height INTEGER\n")
            sf.write(");\n\n")
            sf.write("CREATE TABLE IF NOT EXISTS hotspots (\n")
            sf.write("    id INTEGER PRIMARY KEY AUTOINCREMENT,\n")
            sf.write("    image_uid TEXT,\n")
            sf.write("    position TEXT,\n")
            sf.write("    x REAL,\n")
            sf.write("    y REAL,\n")
            sf.write("    w REAL,\n")
            sf.write("    h REAL,\n")
            sf.write("    FOREIGN KEY (image_uid) REFERENCES image_details (image_uid)\n")
            sf.write(");\n\n")
            
            sf.write("BEGIN TRANSACTION;\n")
            for uid, data in sorted(out_json.items()):
                sf.write(f"INSERT OR REPLACE INTO image_details (image_uid, width, height) VALUES ('{uid}', {data['width']}, {data['height']});\n")
                sf.write(f"DELETE FROM hotspots WHERE image_uid = '{uid}';\n")
                for hs in data["hotspots"]:
                    sf.write(
                        f"INSERT INTO hotspots (image_uid, position, x, y, w, h) VALUES "
                        f"('{uid}', '{hs['position']}', {hs['x']}, {hs['y']}, {hs['w']}, {hs['h']});\n"
                    )
                # If section mappings were loaded, update the host sections table using precise keys
                if image_uid_to_sections_map and uid in image_uid_to_sections_map:
                    for item in image_uid_to_sections_map[uid]:
                        sec_no = item["section_no"]
                        grp_no = item["group_no"]
                        for model in item["model_nos"]:
                            sf.write(
                                f"UPDATE sections SET image = 'images/{uid}.png' "
                                f"WHERE section_no = '{sec_no}' AND group_no = '{grp_no}' AND model_no = '{model}';\n"
                            )
            sf.write("COMMIT;\n")
        print(f"Saved database import script to '{sql_output_path}'")
    except Exception as e:
        print(f"Error generating SQL script: {e}")

    print("Extraction process completed.")


if __name__ == "__main__":
    main()
