# StreamFlix Prototype

A minimal Netflix-like streaming platform on AWS using exactly five services.

## Architecture

| Service | Role |
|---|---|
| **Amazon S3** | Private bucket for frontend files, thumbnails, and HLS video segments |
| **Amazon CloudFront** | CDN — serves all S3 content over HTTPS via Origin Access Control (OAC) |
| **Amazon API Gateway** (HTTP API v2) | Exposes `POST /playback` and `POST /playback/{id}/end` with CORS |
| **AWS Lambda** (Python 3.12) | Validates memberships, enforces per-plan screen limits, tracks sessions |
| **Amazon DynamoDB** | `memberships` table (plan + status) and `sessions` table (active streams + TTL) |

## Requirements

- AWS CLI v2 configured (`aws configure`)
- Python 3.12 with `boto3` (`pip install boto3`)
- ffmpeg (for `media/prepare_media.sh`)
- Docker (optional, only for local run with Floci)

## Step-by-step

### 1. Download free test videos

Place MP4 files in `media/source/` named `video01.mp4` through `video12.mp4`.
Free sources from the Blender Foundation:

```bash
mkdir -p media/source

# Big Buck Bunny (720p)
curl -L "https://download.blender.org/peach/bigbuckbunny_movies/BigBuckBunny_720p_surround.avi" \
     -o media/source/video01.mp4

# Sintel (720p)
curl -L "https://download.blender.org/durian/movies/Sintel.2010.720p.mkv" \
     -o media/source/video02.mp4

# Tears of Steel (720p)
curl -L "https://download.blender.org/tearsofsteel/tearsofsteel-HD.mp4" \
     -o media/source/video03.mp4

# Any additional MP4 as video04.mp4 … video12.mp4
# (the prototype works with just one file; missing entries are skipped)
```

### 2. Transcode to HLS

```bash
bash media/prepare_media.sh
```

Outputs `media/hls/videoNN/master.m3u8` + `.ts` segments and `media/thumbnails/videoNN.jpg`.

### 3. Deploy

```bash
bash setup.sh
```

Creates the CloudFormation stack `streamflix-proto`, uploads assets to S3, and seeds DynamoDB.
Prints the CloudFront URL and API URL when done.

### 4. Open the web UI

Navigate to `https://<CloudFrontDomain>` printed by `setup.sh`.

- Select a test user in the top-right selector.
- Click any title to start streaming.
- Closing the modal sends the end-session request automatically.

### 5. Run automated tests

```bash
python3 client/test_flow.py
```

Runs 6 numbered steps and prints `[PASS]` / `[FAIL]` for each.

### 6. Tear down

```bash
bash teardown.sh
```

Empties all S3 buckets and deletes the CloudFormation stack.

---

## Run locally with Floci

Floci emulates AWS services locally (compatible with the AWS CLI).

```bash
# Start Floci
docker run --rm -d -p 4566:4566 --name floci floci/floci

# Point the AWS CLI and SDK at Floci
export AWS_ENDPOINT_URL=http://localhost:4566
export AWS_ACCESS_KEY_ID=test
export AWS_SECRET_ACCESS_KEY=test
export AWS_DEFAULT_REGION=us-east-1

# Deploy (same commands as above)
bash setup.sh

# Test
python3 client/test_flow.py

# Tear down
bash teardown.sh

# Stop Floci
docker stop floci
```

> **Note:** In local mode, step 2 of `test_flow.py` (CloudFront GET) is skipped automatically
> because CloudFront is not emulated. All Lambda / API Gateway / DynamoDB steps work normally.

---

## Seed users

| userId | Plan | Status | Max screens |
|---|---|---|---|
| `user-basic` | BASIC | ACTIVE | 1 |
| `user-standard` | STANDARD | ACTIVE | 2 |
| `user-inactive` | BASIC | INACTIVE | 1 |
