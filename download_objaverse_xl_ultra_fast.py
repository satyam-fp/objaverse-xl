#!/usr/bin/env python3
"""
Ultra-Fast Parallel Objaverse-XL Downloader

Highly optimized for maximum parallelization and speed:
- Multi-threaded GitHub downloads (up to 64 concurrent)
- Parallel processing for Sketchfab/Smithsonian
- Batch processing with optimal chunk sizes
- Memory-efficient streaming
- Real-time progress monitoring

Capable of downloading all 6M+ assets efficiently.
"""

import os
import sys
import argparse
import asyncio
import aiohttp
import aiofiles
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Tuple
from urllib.parse import urlparse
import time
import threading
from queue import Queue
import json

# Add current directory to Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd
import objaverse.xl as oxl
from objaverse.utils import get_file_hash

# Optimized configuration
TARGET_3D_EXTENSIONS = {
    '.obj', '.glb', '.gltf', '.fbx', '.blend', '.stl', '.ply', 
    '.dae', '.usd', '.usda', '.usdz', '.abc', '.x3d', '.3ds'
}

WORKING_SOURCES = ['github', 'sketchfab', 'smithsonian']

# Performance settings
DEFAULT_GITHUB_WORKERS = 32  # High concurrency for GitHub
DEFAULT_BATCH_SIZE = 1000    # Process in large batches
DEFAULT_TIMEOUT = 30         # Request timeout
DEFAULT_CHUNK_SIZE = 8192    # Download chunk size


class ProgressTracker:
    """Thread-safe progress tracking."""
    
    def __init__(self, total_files: int):
        self.total_files = total_files
        self.completed = 0
        self.errors = 0
        self.start_time = time.time()
        self.lock = threading.Lock()
        self.last_update = 0
    
    def update(self, success: bool = True):
        with self.lock:
            if success:
                self.completed += 1
            else:
                self.errors += 1
            
            # Print progress every 100 files or every 10 seconds
            now = time.time()
            if (self.completed + self.errors) % 100 == 0 or (now - self.last_update) > 10:
                self.print_progress()
                self.last_update = now
    
    def print_progress(self):
        elapsed = time.time() - self.start_time
        total_processed = self.completed + self.errors
        
        if elapsed > 0:
            rate = total_processed / elapsed
            success_rate = (self.completed / total_processed * 100) if total_processed > 0 else 0
            
            remaining = self.total_files - total_processed
            eta = remaining / rate if rate > 0 else 0
            
            print(f"📊 Progress: {total_processed:,}/{self.total_files:,} "
                  f"({success_rate:.1f}% success, {rate:.1f} files/sec, "
                  f"ETA: {eta/60:.1f}min)")


async def download_github_file_async(
    session: aiohttp.ClientSession,
    file_url: str,
    download_dir: str,
    progress: ProgressTracker,
    expected_sha256: str = None
) -> Tuple[str, bool]:
    """Async download of GitHub file."""
    try:
        # Convert to raw URL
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
            progress.update(False)
            return file_url, False
        
        # Create directory
        repo_dir = Path(download_dir) / 'github' / 'files' / owner / repo
        repo_dir.mkdir(parents=True, exist_ok=True)
        file_path = repo_dir / filename
        
        # Download file
        async with session.get(raw_url, timeout=aiohttp.ClientTimeout(total=DEFAULT_TIMEOUT)) as response:
            if response.status == 200:
                async with aiofiles.open(file_path, 'wb') as f:
                    async for chunk in response.content.iter_chunked(DEFAULT_CHUNK_SIZE):
                        await f.write(chunk)
                
                # Quick size check
                if file_path.stat().st_size > 0:
                    progress.update(True)
                    return file_url, True
                else:
                    file_path.unlink(missing_ok=True)
                    progress.update(False)
                    return file_url, False
            else:
                progress.update(False)
                return file_url, False
                
    except Exception as e:
        progress.update(False)
        return file_url, False


async def download_github_batch_async(
    github_files: pd.DataFrame,
    download_dir: str,
    max_workers: int = DEFAULT_GITHUB_WORKERS
) -> Dict[str, int]:
    """Download GitHub files with high concurrency."""
    
    if len(github_files) == 0:
        return {'success': 0, 'error': 0}
    
    print(f"\n🚀 Ultra-fast GitHub download: {len(github_files):,} files with {max_workers} workers")
    
    progress = ProgressTracker(len(github_files))
    
    # Configure session with connection pooling
    connector = aiohttp.TCPConnector(
        limit=max_workers * 2,  # Connection pool
        limit_per_host=max_workers,
        ttl_dns_cache=300,
        use_dns_cache=True,
    )
    
    timeout = aiohttp.ClientTimeout(total=DEFAULT_TIMEOUT, connect=10)
    
    async with aiohttp.ClientSession(
        connector=connector,
        timeout=timeout,
        headers={'User-Agent': 'Objaverse-XL-Downloader/1.0'}
    ) as session:
        
        # Create semaphore to limit concurrent downloads
        semaphore = asyncio.Semaphore(max_workers)
        
        async def download_with_semaphore(row):
            async with semaphore:
                return await download_github_file_async(
                    session=session,
                    file_url=row['fileIdentifier'],
                    download_dir=download_dir,
                    progress=progress,
                    expected_sha256=row.get('sha256')
                )
        
        # Execute all downloads concurrently
        tasks = [download_with_semaphore(row) for _, row in github_files.iterrows()]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Count results
        success_count = sum(1 for _, success in results if isinstance(success, bool) and success)
        error_count = len(results) - success_count
        
        progress.print_progress()  # Final progress
        
        return {'success': success_count, 'error': error_count}


def download_non_github_parallel(
    non_github_files: pd.DataFrame,
    download_dir: str,
    max_processes: int = 4
) -> Dict[str, int]:
    """Download non-GitHub files with parallel processing."""
    
    if len(non_github_files) == 0:
        return {'success': 0, 'error': 0}
    
    print(f"\n🌐 Parallel non-GitHub download: {len(non_github_files):,} files")
    
    # Group by source for efficient processing
    sources = non_github_files['source'].unique()
    total_downloaded = 0
    
    for source in sources:
        source_files = non_github_files[non_github_files['source'] == source]
        print(f"\n📦 Downloading {len(source_files):,} {source} files...")
        
        try:
            downloaded = oxl.download_objects(
                objects=source_files,
                download_dir=download_dir,
                processes=max_processes,  # Use parallel processing
                save_repo_format="files"
            )
            
            source_count = len(downloaded)
            total_downloaded += source_count
            print(f"✅ {source}: {source_count:,} files downloaded")
            
        except Exception as e:
            print(f"❌ {source} download failed: {e}")
    
    return {'success': total_downloaded, 'error': 0}


def filter_3d_files_optimized(annotations: pd.DataFrame) -> pd.DataFrame:
    """Optimized 3D file filtering."""
    
    def is_3d_row(row):
        # Fast path: check fileType first (most common)
        if 'fileType' in row and row['fileType']:
            return f".{row['fileType'].lower()}" in TARGET_3D_EXTENSIONS
        
        # Fallback: check URL for GitHub
        if row['source'] == 'github':
            return Path(row['fileIdentifier']).suffix.lower() in TARGET_3D_EXTENSIONS
        
        return False
    
    # Vectorized operation where possible
    mask = annotations.apply(is_3d_row, axis=1)
    return annotations[mask].copy()


def download_objaverse_xl_ultra_fast(
    download_dir: str = "~/Downloads/objaverse-xl-ultra",
    max_objects: int = None,
    sources: List[str] = None,
    github_workers: int = DEFAULT_GITHUB_WORKERS,
    batch_size: int = DEFAULT_BATCH_SIZE,
    non_github_processes: int = 4
):
    """Ultra-fast download with maximum parallelization."""
    
    if sources is None:
        sources = WORKING_SOURCES
    
    # Validate sources
    sources = [s for s in sources if s in WORKING_SOURCES]
    if not sources:
        print(f"❌ No working sources specified. Available: {WORKING_SOURCES}")
        return {}
    
    download_dir = os.path.expanduser(download_dir)
    os.makedirs(download_dir, exist_ok=True)
    
    print(f"🚀 Ultra-Fast Objaverse-XL Downloader")
    print(f"📁 Download directory: {download_dir}")
    print(f"📊 Sources: {', '.join(sources)}")
    print(f"⚡ GitHub workers: {github_workers}")
    print(f"⚡ Non-GitHub processes: {non_github_processes}")
    print(f"📦 Batch size: {batch_size:,}")
    if max_objects:
        print(f"🔢 Max objects: {max_objects:,}")
    print()
    
    # Load annotations
    print("📋 Loading annotations...")
    start_time = time.time()
    
    annotations = oxl.get_annotations()
    annotations = annotations[annotations['source'].isin(sources)]
    
    print(f"📊 Found {len(annotations):,} total objects from sources")
    
    # Filter to 3D files
    annotations_3d = filter_3d_files_optimized(annotations)
    print(f"🎯 Found {len(annotations_3d):,} 3D asset files")
    
    # Limit if specified
    if max_objects and len(annotations_3d) > max_objects:
        annotations_3d = annotations_3d.head(max_objects)
        print(f"🔢 Limited to {max_objects:,} objects")
    
    # Show breakdown
    print(f"\n📈 File type breakdown:")
    file_types = annotations_3d.apply(
        lambda row: f".{row['fileType'].lower()}" if 'fileType' in row and row['fileType'] 
        else Path(row['fileIdentifier']).suffix.lower(), axis=1
    )
    for ext, count in file_types.value_counts().head(10).items():
        print(f"  {ext}: {count:,} files")
    
    print(f"\n📊 Source breakdown:")
    for source, count in annotations_3d['source'].value_counts().items():
        print(f"  {source}: {count:,} files")
    
    load_time = time.time() - start_time
    print(f"\n⏱️  Metadata loaded in {load_time:.1f} seconds")
    
    # Separate files by source type
    github_files = annotations_3d[annotations_3d['source'] == 'github']
    non_github_files = annotations_3d[annotations_3d['source'] != 'github']
    
    print(f"\n🔄 Starting ultra-fast parallel download...")
    download_start = time.time()
    
    total_results = {'success': 0, 'error': 0}
    
    # Process GitHub files with async (fastest)
    if len(github_files) > 0:
        # Process in batches if very large
        github_batches = [github_files[i:i+batch_size] for i in range(0, len(github_files), batch_size)]
        
        for i, batch in enumerate(github_batches, 1):
            print(f"\n📁 Processing GitHub batch {i}/{len(github_batches)} ({len(batch):,} files)")
            
            # Run async download
            batch_results = asyncio.run(
                download_github_batch_async(batch, download_dir, github_workers)
            )
            
            total_results['success'] += batch_results['success']
            total_results['error'] += batch_results['error']
    
    # Process non-GitHub files with multiprocessing
    if len(non_github_files) > 0:
        non_github_results = download_non_github_parallel(
            non_github_files, download_dir, non_github_processes
        )
        total_results['success'] += non_github_results['success']
        total_results['error'] += non_github_results['error']
    
    # Final summary
    download_time = time.time() - download_start
    total_time = time.time() - start_time
    total_attempted = len(annotations_3d)
    
    print(f"\n🎉 Ultra-Fast Download Completed!")
    print(f"✅ Successful: {total_results['success']:,}")
    print(f"❌ Errors: {total_results['error']:,}")
    print(f"📊 Success Rate: {(total_results['success']/total_attempted)*100:.1f}%")
    print(f"⏱️  Download Time: {download_time/60:.1f} minutes")
    print(f"⏱️  Total Time: {total_time/60:.1f} minutes")
    print(f"🚀 Average Speed: {total_results['success']/download_time:.1f} files/second")
    print(f"📁 Files saved to: {download_dir}")
    
    return total_results


def main():
    """Main entry point with optimized defaults."""
    parser = argparse.ArgumentParser(
        description="Ultra-Fast Parallel Objaverse-XL Downloader",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Performance Optimizations:
- Async GitHub downloads with high concurrency (default: 32 workers)
- Parallel processing for Sketchfab/Smithsonian
- Batch processing for memory efficiency
- Connection pooling and DNS caching
- Real-time progress monitoring

Examples:
  # Maximum speed with all optimizations
  python download_objaverse_xl_ultra_fast.py --max_objects 10000 --github_workers 64
  
  # Download all GitHub files (fastest source)
  python download_objaverse_xl_ultra_fast.py --sources github --github_workers 128
  
  # Balanced download from all sources
  python download_objaverse_xl_ultra_fast.py --max_objects 100000 --github_workers 48
  
  # Full dataset download (6M+ files)
  python download_objaverse_xl_ultra_fast.py --github_workers 64 --batch_size 2000
        """
    )
    
    parser.add_argument(
        "--download_dir",
        type=str,
        default="~/Downloads/objaverse-xl-ultra",
        help="Directory to download 3D assets to"
    )
    
    parser.add_argument(
        "--max_objects",
        type=int,
        default=None,
        help="Maximum number of 3D objects to download (default: all)"
    )
    
    parser.add_argument(
        "--sources",
        nargs='+',
        default=WORKING_SOURCES,
        choices=WORKING_SOURCES,
        help="Sources to download from"
    )
    
    parser.add_argument(
        "--github_workers",
        type=int,
        default=DEFAULT_GITHUB_WORKERS,
        help="Number of concurrent GitHub downloads (default: 32, max recommended: 128)"
    )
    
    parser.add_argument(
        "--batch_size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help="Batch size for processing (default: 1000)"
    )
    
    parser.add_argument(
        "--non_github_processes",
        type=int,
        default=4,
        help="Number of processes for non-GitHub downloads (default: 4)"
    )
    
    args = parser.parse_args()
    
    # Validate GitHub workers
    if args.github_workers > 128:
        print("⚠️  Warning: GitHub workers > 128 may cause rate limiting")
    
    try:
        results = download_objaverse_xl_ultra_fast(
            download_dir=args.download_dir,
            max_objects=args.max_objects,
            sources=args.sources,
            github_workers=args.github_workers,
            batch_size=args.batch_size,
            non_github_processes=args.non_github_processes
        )
        
        if results['success'] > 0:
            print(f"\n✨ Ultra-fast download completed! {results['success']:,} 3D assets downloaded")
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
