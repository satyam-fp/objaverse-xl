#!/usr/bin/env python3
"""
Final Optimized Script: Download 3D Assets from Objaverse-XL

Downloads 3D assets from the 3 working sources:
- GitHub: 5.2M objects (.obj, .fbx, .blend, .stl, .ply, etc.)
- Sketchfab: 796K objects (.glb)
- Smithsonian: 2.4K objects (.glb)

Total: 6+ million 3D assets available

Usage:
    python download_objaverse_xl_final.py --max_objects 1000
    python download_objaverse_xl_final.py --sources github sketchfab --max_objects 5000
"""

import os
import sys
import argparse
import requests
from pathlib import Path
from typing import Dict, List
from urllib.parse import urlparse

# Add current directory to Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd
import objaverse.xl as oxl
from objaverse.utils import get_file_hash

# 3D file extensions to download
TARGET_3D_EXTENSIONS = {
    '.obj', '.glb', '.gltf', '.fbx', '.blend', '.stl', '.ply', 
    '.dae', '.usd', '.usda', '.usdz', '.abc', '.x3d', '.3ds'
}

# Working sources (Thingiverse excluded due to API restrictions)
WORKING_SOURCES = ['github', 'sketchfab', 'smithsonian']


def is_3d_file(filename: str) -> bool:
    """Check if a file is a 3D asset based on its extension."""
    return Path(filename).suffix.lower() in TARGET_3D_EXTENSIONS


def download_github_file(file_url: str, download_dir: str, expected_sha256: str = None) -> Dict:
    """Download a single 3D file directly from GitHub."""
    try:
        # Convert GitHub blob URL to raw URL
        if 'github.com' in file_url and '/blob/' in file_url:
            raw_url = file_url.replace('github.com', 'raw.githubusercontent.com').replace('/blob/', '/')
        else:
            raw_url = file_url
        
        # Extract file info
        parsed_url = urlparse(file_url)
        path_parts = parsed_url.path.split('/')
        
        if len(path_parts) >= 5:
            owner = path_parts[1]
            repo = path_parts[2] 
            filename = path_parts[-1]
        else:
            return {'status': 'error', 'message': 'Invalid URL format'}
        
        # Create directory structure
        repo_dir = os.path.join(download_dir, 'github', 'files', owner, repo)
        os.makedirs(repo_dir, exist_ok=True)
        
        # Download the file
        response = requests.get(raw_url, timeout=30, stream=True)
        response.raise_for_status()
        
        file_path = os.path.join(repo_dir, filename)
        with open(file_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        
        file_size = os.path.getsize(file_path)
        if file_size == 0:
            os.remove(file_path)
            return {'status': 'error', 'message': 'Empty file'}
        
        # Verify SHA256 if provided
        actual_sha256 = None
        if expected_sha256:
            actual_sha256 = get_file_hash(file_path)
            status = 'success' if actual_sha256 == expected_sha256 else 'modified'
        else:
            status = 'success'
        
        return {
            'status': status,
            'path': file_path,
            'size': file_size,
            'sha256': actual_sha256
        }
        
    except Exception as e:
        return {'status': 'error', 'message': str(e)}


# Global handlers for non-GitHub sources
def handle_found(local_path, file_identifier, sha256, metadata):
    try:
        import json
        meta = json.loads(metadata) if isinstance(metadata, str) else metadata
        filename = meta.get('filename', Path(local_path).name)
    except:
        filename = Path(local_path).name
    print(f"  ✅ {filename} -> {local_path}")

def handle_missing(file_identifier, sha256, metadata):
    print(f"  ❌ Missing: {Path(file_identifier).name}")


def filter_3d_files(annotations: pd.DataFrame) -> pd.DataFrame:
    """Filter annotations to only include 3D files."""
    def is_3d_row(row):
        # Check fileType column first (for Sketchfab, Smithsonian)
        if 'fileType' in row and row['fileType']:
            file_ext = f".{row['fileType'].lower()}"
            if file_ext in TARGET_3D_EXTENSIONS:
                return True
        
        # For GitHub, check URL
        if row['source'] == 'github':
            return is_3d_file(row['fileIdentifier'])
        
        return False
    
    annotations['is_3d'] = annotations.apply(is_3d_row, axis=1)
    return annotations[annotations['is_3d']].copy()


def get_file_extension(row):
    """Get file extension for a row."""
    if 'fileType' in row and row['fileType']:
        return f".{row['fileType'].lower()}"
    elif row['source'] == 'github':
        return Path(row['fileIdentifier']).suffix.lower()
    return ''


def download_objaverse_xl(
    download_dir: str = "~/Downloads/objaverse-xl-final",
    max_objects: int = 1000,
    sources: List[str] = None,
    processes: int = 4
):
    """Download 3D assets from Objaverse-XL working sources."""
    
    if sources is None:
        sources = WORKING_SOURCES
    
    # Validate sources
    invalid_sources = set(sources) - set(WORKING_SOURCES)
    if invalid_sources:
        print(f"⚠️  Warning: Skipping non-working sources: {invalid_sources}")
        print(f"   (Thingiverse has API restrictions)")
        sources = [s for s in sources if s in WORKING_SOURCES]
    
    if not sources:
        print(f"❌ No working sources specified. Available: {WORKING_SOURCES}")
        return {}
    
    download_dir = os.path.expanduser(download_dir)
    os.makedirs(download_dir, exist_ok=True)
    
    print(f"🎯 Objaverse-XL Final Downloader")
    print(f"📁 Download directory: {download_dir}")
    print(f"🔢 Max objects: {max_objects:,}")
    print(f"📊 Sources: {', '.join(sources)}")
    print(f"⚡ Processes: {processes}")
    print()
    
    # Load annotations
    print("📋 Loading annotations...")
    annotations = oxl.get_annotations()
    
    # Filter by sources
    annotations = annotations[annotations['source'].isin(sources)]
    print(f"📊 Found {len(annotations):,} total objects from selected sources")
    
    # Filter to 3D files only
    annotations_3d = filter_3d_files(annotations)
    print(f"🎯 Found {len(annotations_3d):,} 3D asset files")
    
    # Limit objects
    if len(annotations_3d) > max_objects:
        annotations_3d = annotations_3d.head(max_objects)
        print(f"🔢 Limited to {max_objects:,} objects for this download")
    
    # Show file type breakdown
    print(f"\n📈 File type breakdown:")
    file_types = annotations_3d.apply(get_file_extension, axis=1)
    type_counts = file_types.value_counts()
    for ext, count in type_counts.head(10).items():
        print(f"  {ext}: {count:,} files")
    
    # Show source breakdown
    print(f"\n📊 Source breakdown:")
    source_counts = annotations_3d['source'].value_counts()
    for source, count in source_counts.items():
        print(f"  {source}: {count:,} files")
    
    print(f"\n🔄 Starting download...")
    
    # Separate GitHub and non-GitHub files
    github_files = annotations_3d[annotations_3d['source'] == 'github']
    non_github_files = annotations_3d[annotations_3d['source'] != 'github']
    
    results = {'success': 0, 'error': 0, 'modified': 0}
    
    # Download GitHub files directly (faster)
    if len(github_files) > 0:
        print(f"\n📁 Downloading {len(github_files):,} GitHub files...")
        for idx, (_, row) in enumerate(github_files.iterrows(), 1):
            filename = Path(row['fileIdentifier']).name
            print(f"[{idx:,}/{len(github_files):,}] {filename}")
            
            result = download_github_file(
                file_url=row['fileIdentifier'],
                download_dir=download_dir,
                expected_sha256=row.get('sha256')
            )
            
            results[result['status']] += 1
            
            if result['status'] == 'success':
                print(f"  ✅ {result['path']} ({result['size']:,} bytes)")
            elif result['status'] == 'modified':
                print(f"  ⚠️  {result['path']} (SHA256 mismatch)")
            elif result['status'] == 'error':
                print(f"  ❌ {result['message']}")
            
            # Progress update every 50 files
            if idx % 50 == 0:
                success_rate = (results['success'] / idx) * 100
                print(f"\n📊 GitHub Progress: {idx:,}/{len(github_files):,} ({success_rate:.1f}% success)")
    
    # Download non-GitHub files using official downloaders
    if len(non_github_files) > 0:
        print(f"\n🌐 Downloading {len(non_github_files):,} files from {non_github_files['source'].unique().tolist()}...")
        
        downloaded = oxl.download_objects(
            objects=non_github_files,
            download_dir=download_dir,
            processes=1,  # Keep single process to avoid issues
            handle_found_object=handle_found,
            handle_missing_object=handle_missing,
            save_repo_format="files"
        )
        
        results['success'] += len(downloaded)
    
    # Final summary
    total_attempted = len(annotations_3d)
    print(f"\n🎉 Download Completed!")
    print(f"✅ Successful: {results['success']:,}")
    print(f"⚠️  Modified: {results['modified']:,}")
    print(f"❌ Errors: {results['error']:,}")
    print(f"📊 Success Rate: {(results['success']/total_attempted)*100:.1f}%")
    print(f"📁 Files saved to: {download_dir}")
    
    return results


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Download 3D assets from Objaverse-XL (Final Version)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Working Sources (6M+ objects total):
  github      : 5.2M objects (.obj, .fbx, .blend, .stl, .ply, etc.)
  sketchfab   : 796K objects (.glb)
  smithsonian : 2.4K objects (.glb)

Examples:
  # Download 1000 objects from all working sources
  python download_objaverse_xl_final.py --max_objects 1000
  
  # Download 5000 objects from GitHub and Sketchfab only
  python download_objaverse_xl_final.py --sources github sketchfab --max_objects 5000
  
  # Download to specific directory
  python download_objaverse_xl_final.py --download_dir /data/3d-assets --max_objects 10000
        """
    )
    
    parser.add_argument(
        "--download_dir",
        type=str,
        default="~/Downloads/objaverse-xl-final",
        help="Directory to download 3D assets to"
    )
    
    parser.add_argument(
        "--max_objects",
        type=int,
        default=1000,
        help="Maximum number of 3D objects to download"
    )
    
    parser.add_argument(
        "--sources",
        nargs='+',
        default=WORKING_SOURCES,
        choices=WORKING_SOURCES + ['thingiverse'],  # Allow thingiverse for warning
        help="Sources to download from"
    )
    
    parser.add_argument(
        "--processes",
        type=int,
        default=4,
        help="Number of processes for parallel downloading"
    )
    
    args = parser.parse_args()
    
    try:
        results = download_objaverse_xl(
            download_dir=args.download_dir,
            max_objects=args.max_objects,
            sources=args.sources,
            processes=args.processes
        )
        
        if results['success'] > 0:
            print(f"\n✨ Success! Downloaded {results['success']:,} 3D assets")
        else:
            print(f"\n⚠️  No 3D assets were successfully downloaded")
            
    except KeyboardInterrupt:
        print("\n🛑 Download interrupted by user.")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Download failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
