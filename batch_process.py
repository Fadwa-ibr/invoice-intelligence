"""Batch-process a folder, .zip, or .rar of invoice PDFs through the extraction pipeline.

Usage:
    python batch_process.py <path>

<path> can be:
    - a folder containing PDFs (searched recursively)
    - a .zip archive of PDFs
    - a .rar archive of PDFs (requires the `rarfile` package and the `unrar` binary)
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import zipfile

from extract import process_invoice


def _extract_zip(archive_path, dest_dir):
    with zipfile.ZipFile(archive_path) as zf:
        zf.extractall(dest_dir)


def _extract_rar(archive_path, dest_dir):
    try:
        import rarfile
    except ImportError:
        raise RuntimeError(
            "RAR support requires the 'rarfile' package (pip install rarfile) "
            "and the 'unrar' command-line tool installed on the system."
        )
    with rarfile.RarFile(archive_path) as rf:
        rf.extractall(dest_dir)


def collect_pdfs(input_path):
    """Resolve input_path (folder/zip/rar) to a list of PDF file paths.

    Returns (pdf_paths, cleanup_dir) - cleanup_dir is a temp dir to remove
    afterwards, or None if nothing needs cleaning up.
    """
    cleanup_dir = None

    if os.path.isdir(input_path):
        search_root = input_path
    elif zipfile.is_zipfile(input_path):
        cleanup_dir = tempfile.mkdtemp(prefix="invoices_zip_")
        _extract_zip(input_path, cleanup_dir)
        search_root = cleanup_dir
    elif input_path.lower().endswith(".rar"):
        cleanup_dir = tempfile.mkdtemp(prefix="invoices_rar_")
        _extract_rar(input_path, cleanup_dir)
        search_root = cleanup_dir
    else:
        raise ValueError(f"Unsupported input: {input_path} (expected a folder, .zip, or .rar)")

    pdf_paths = []
    for root, _dirs, files in os.walk(search_root):
        for name in files:
            if name.lower().endswith(".pdf"):
                pdf_paths.append(os.path.join(root, name))

    return sorted(pdf_paths), cleanup_dir


def run_batch(input_path):
    pdf_paths, cleanup_dir = collect_pdfs(input_path)
    results = []
    try:
        if not pdf_paths:
            print(f"No PDF files found in {input_path}")
            return results

        print(f"Found {len(pdf_paths)} PDF(s). Processing...\n")
        for i, pdf_path in enumerate(pdf_paths, start=1):
            label = os.path.relpath(pdf_path, cleanup_dir) if cleanup_dir else pdf_path
            print(f"[{i}/{len(pdf_paths)}] {label}")
            try:
                data, issues, status = process_invoice(pdf_path)
                results.append({"file": label, "status": status, "issues": issues, "data": data})
                tag = "OK" if status == "valid" else status.upper()
                print(f"  -> {tag}" + (f" ({len(issues)} issue(s))" if issues else ""))
            except Exception as e:
                results.append({"file": label, "status": "error", "issues": [str(e)], "data": None})
                print(f"  -> ERROR: {e}")
    finally:
        if cleanup_dir:
            shutil.rmtree(cleanup_dir, ignore_errors=True)

    return results


def main():
    parser = argparse.ArgumentParser(description="Batch-process invoice PDFs from a folder, zip, or rar.")
    parser.add_argument("input_path", help="Path to a folder, .zip, or .rar containing invoice PDFs")
    parser.add_argument("-o", "--output", help="Optional path to write results as JSON")
    args = parser.parse_args()

    if not os.path.exists(args.input_path):
        print(f"Path not found: {args.input_path}")
        sys.exit(1)

    results = run_batch(args.input_path)

    counts = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print("\nSummary:", ", ".join(f"{k}: {v}" for k, v in counts.items()) or "no invoices processed")

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
        print(f"Results written to {args.output}")


if __name__ == "__main__":
    main()
