#!/usr/bin/env python3
"""
Check Download Statistics for Objaverse-XL Downloads

Analyzes downloaded 3D assets from all sources and provides detailed statistics.
"""

import os
import sys
from pathlib import Path
from collections import defaultdict, Counter
import json

# 3D file extensions to check
TARGET_3D_EXTENSIONS = {
    '.obj', '.glb', '.gltf', '.fbx', '.blend', '.stl', '.ply', 
    '.dae', '.usd', '.usda', '.usdz', '.abc', '.x3d', '.3ds'
}

def get_file_size_mb(file_path):
    """Get file size in MB."""
    try:
        return os.path.getsize(file_path) / (1024 * 1024)
    except:
        return 0

def analyze_directory(download_dir):
    """Analyze downloaded files in a directory."""
    download_path = Path(download_dir).expanduser()
    
    if not download_path.exists():
        print(f"❌ Directory not found: {download_path}")
        return None
    
    stats = {
        'total_files': 0,
        'total_size_mb': 0,
        'by_source': defaultdict(lambda: {'count': 0, 'size_mb': 0, 'extensions': Counter()}),
        'by_extension': Counter(),
        'size_ranges': {
            'tiny': 0,      # < 1MB
            'small': 0,     # 1-10MB
            'medium': 0,    # 10-100MB
            'large': 0,     # 100MB+
        }
    }
    
    print(f"🔍 Scanning: {download_path}")
    
    # Walk through all files
    for file_path in download_path.rglob('*'):
        if file_path.is_file() and file_path.suffix.lower() in TARGET_3D_EXTENSIONS:
            # Get file info
            size_mb = get_file_size_mb(file_path)
            extension = file_path.suffix.lower()
            
            # Determine source from path
            parts = file_path.relative_to(download_path).parts
            source = parts[0] if len(parts) > 0 else 'unknown'
            
            # Update stats
            stats['total_files'] += 1
            stats['total_size_mb'] += size_mb
            stats['by_extension'][extension] += 1
            
            stats['by_source'][source]['count'] += 1
            stats['by_source'][source]['size_mb'] += size_mb
            stats['by_source'][source]['extensions'][extension] += 1
            
            # Size categories
            if size_mb < 1:
                stats['size_ranges']['tiny'] += 1
            elif size_mb < 10:
                stats['size_ranges']['small'] += 1
            elif size_mb < 100:
                stats['size_ranges']['medium'] += 1
            else:
                stats['size_ranges']['large'] += 1
    
    return stats

def print_stats(stats, directory_name):
    """Print formatted statistics."""
    if not stats or stats['total_files'] == 0:
        print(f"📂 {directory_name}: No 3D files found")
        return
    
    print(f"\n📂 {directory_name}")
    print(f"{'='*50}")
    
    # Overall stats
    print(f"📊 Total Files: {stats['total_files']:,}")
    print(f"💾 Total Size: {stats['total_size_mb']:.1f} MB ({stats['total_size_mb']/1024:.1f} GB)")
    print(f"📏 Average Size: {stats['total_size_mb']/stats['total_files']:.1f} MB per file")
    
    # By source
    print(f"\n📁 By Source:")
    for source, data in sorted(stats['by_source'].items()):
        avg_size = data['size_mb'] / data['count'] if data['count'] > 0 else 0
        print(f"  {source}: {data['count']:,} files ({data['size_mb']:.1f} MB, avg: {avg_size:.1f} MB)")
        
        # Top extensions for this source
        top_exts = data['extensions'].most_common(3)
        if top_exts:
            ext_str = ", ".join([f"{ext}({count})" for ext, count in top_exts])
            print(f"    └─ Extensions: {ext_str}")
    
    # By extension
    print(f"\n🎯 By File Type:")
    for ext, count in stats['by_extension'].most_common():
        percentage = (count / stats['total_files']) * 100
        print(f"  {ext}: {count:,} files ({percentage:.1f}%)")
    
    # By size range
    print(f"\n📏 By Size Range:")
    total = stats['total_files']
    for range_name, count in stats['size_ranges'].items():
        percentage = (count / total) * 100 if total > 0 else 0
        range_desc = {
            'tiny': '< 1MB',
            'small': '1-10MB', 
            'medium': '10-100MB',
            'large': '100MB+'
        }
        print(f"  {range_desc[range_name]}: {count:,} files ({percentage:.1f}%)")

def main():
    """Main function to check download statistics."""
    print("🔍 Objaverse-XL Download Statistics Checker")
    print("=" * 50)
    
    # Common download directories
    download_dirs = [
        "~/Downloads/objaverse-xl-ultra",
        "~/Downloads/objaverse-xl-final", 
        "~/Downloads/3d-data/objaverse-xl",
        "~/Downloads/3d-data/objaverse-xl-3d-only",
        "~/.objaverse"
    ]
    
    # Check command line arguments
    if len(sys.argv) > 1:
        download_dirs = sys.argv[1:]
    
    total_stats = {
        'directories': 0,
        'total_files': 0,
        'total_size_mb': 0,
        'all_sources': set(),
        'all_extensions': Counter()
    }
    
    # Analyze each directory
    for download_dir in download_dirs:
        dir_path = Path(download_dir).expanduser()
        dir_name = dir_path.name
        
        stats = analyze_directory(download_dir)
        
        if stats and stats['total_files'] > 0:
            print_stats(stats, f"{dir_name} ({download_dir})")
            
            # Update totals
            total_stats['directories'] += 1
            total_stats['total_files'] += stats['total_files']
            total_stats['total_size_mb'] += stats['total_size_mb']
            total_stats['all_sources'].update(stats['by_source'].keys())
            total_stats['all_extensions'].update(stats['by_extension'])
        else:
            print(f"\n📂 {dir_name} ({download_dir}): No files found or directory doesn't exist")
    
    # Print summary
    if total_stats['directories'] > 0:
        print(f"\n🎯 SUMMARY ACROSS ALL DIRECTORIES")
        print(f"{'='*50}")
        print(f"📁 Directories with files: {total_stats['directories']}")
        print(f"📊 Total Files: {total_stats['total_files']:,}")
        print(f"💾 Total Size: {total_stats['total_size_mb']:.1f} MB ({total_stats['total_size_mb']/1024:.1f} GB)")
        if total_stats['total_files'] > 0:
            print(f"📏 Average Size: {total_stats['total_size_mb']/total_stats['total_files']:.1f} MB per file")
        
        print(f"\n🌐 Sources Found: {', '.join(sorted(total_stats['all_sources']))}")
        
        print(f"\n🎯 All Extensions:")
        for ext, count in total_stats['all_extensions'].most_common():
            percentage = (count / total_stats['total_files']) * 100
            print(f"  {ext}: {count:,} files ({percentage:.1f}%)")
    else:
        print(f"\n❌ No 3D files found in any directory")
    
    print(f"\n✨ Statistics check complete!")

if __name__ == "__main__":
    main()
