### Complete Objaverse-XL Dataset Download Guide

TO setup:
```bash
# 1. Install dependencies
pip install -r download_requirements.txt
pip install -e .

# 2. Start downloading all 10M+ objects
# Download ALL 6M+ files (estimated 2-4 hours)
python download_objaverse_xl_ultra_fast.py \
    --github_workers 64 \
    --batch_size 5000 \
    --non_github_processes 8

# Expected completion: 2-4 hours for full dataset

# 3. Check download statistics
python check_download_stats.py
```