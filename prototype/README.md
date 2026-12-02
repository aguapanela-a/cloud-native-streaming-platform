# StreamFlix Prototype

A minimal Netflix-like streaming platform on AWS using exactly five services.
It implements the **playback session initiation** flow: a user clicks a title, the
Playback Lambda validates the membership and the per-plan screen limit, records the
session, and the browser streams the video (HLS) through CloudFront.

## Architecture

| Service | Role |
|---|---|
| **Amazon S3** | Private bucket for the web client, thumbnails, and HLS video segments |
| **Amazon CloudFront** | CDN — serves all S3 content over HTTPS via Origin Access Control (OAC) |
| **Amazon API Gateway** (HTTP API v2) | Exposes `POST /playback` and `POST /playback/{sessionId}/end` with CORS |
| **AWS Lambda** (Python 3.12) | Validates memberships, enforces per-plan screen limits, tracks sessions |
| **Amazon DynamoDB** | `memberships` table (plan, status, max screens) and `sessions` table (active/ended sessions, 24 h TTL) |

```
Click → API Gateway → Lambda Playback → DynamoDB (validate membership + screen limit, store session)
                                    ↳ returns manifestUrl
Video: browser (hls.js) → CloudFront → S3 (master.m3u8 + .ts segments)
```

## Requirements

- **Linux, macOS or WSL2** (the scripts are bash; they do not run in PowerShell)
- AWS CLI v2
- Python 3.12 + `venv`
- ffmpeg
- Docker (only for the local run with Floci)

On Ubuntu/Debian:

```bash
sudo apt install -y python3-venv ffmpeg unzip dos2unix
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o awscliv2.zip \
  && unzip -q awscliv2.zip && sudo ./aws/install && rm -rf aws awscliv2.zip
```

### Python environment (repository root)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install boto3
```

Activate it (`source .venv/bin/activate`) in every new terminal.

### Prepare the scripts

If the repository was cloned on Windows, convert line endings first:

```bash
cd prototype
dos2unix setup.sh teardown.sh media/prepare_media.sh
chmod +x setup.sh teardown.sh media/prepare_media.sh
```

## AWS account setup (real deployment)

Skip this section if you only run locally with Floci.

1. **Create a budget** (Billing and Cost Management → Budgets → *Monthly cost budget*,
   e.g. USD 10) so you get an email alert before spending credits unexpectedly.
2. **Create an IAM user for the CLI** (IAM → Users → Create user, e.g. `streamflix-deployer`,
   no console access, policy `AdministratorAccess` for the prototype) and create an
   **access key** for the *Command Line Interface* use case. Never commit the keys.
3. **Find your account's home region.** New AWS accounts are created as a *project* that is
   pinned to a home region; calls to other regions fail with
   `explicit deny in a service control policy`. Check it at **settings.aws.com → Projects →
   your project → Additional info → Region**.
4. **Configure the CLI** (in a terminal without the Floci variables):

   ```bash
   unset AWS_ENDPOINT_URL AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY
   aws configure                          # access key, secret, home region, json
   export AWS_DEFAULT_REGION=us-east-2    # your home region — the scripts read this variable
   aws sts get-caller-identity            # must show your real account ID
   aws lambda list-functions --max-items 1   # regional check: must not return AccessDenied
   ```

   Add `export AWS_DEFAULT_REGION=<home-region>` to `~/.bashrc` so new terminals keep it.

## Step-by-step

### 1. Get the test videos

Videos are **not** stored in the repository. Use short, open-license films
(2–4 minutes) from the Blender Foundation:

- **video.blender.org** (official PeerTube): open the film → `…` → **Download** → MP4 (720p/1080p).
  Suggested: *Caminandes: Llamigos*, *Glass Half*, *Coffee Run*.
- **Wikimedia Commons** (`.ogv` / `.webm`): convert to MP4 first:

  ```bash
  ffmpeg -i input.ogv -c:v libx264 -preset fast -crf 23 -c:a aac -b:a 128k media/source/video01.mp4
  ```

Save them as `media/source/video01.mp4` … `video12.mp4` (the prototype works with
one or more files; missing numbers are skipped). Update the titles in
`client/web/catalog.json` so they match the downloaded films.

### 2. Transcode to HLS

```bash
./media/prepare_media.sh
```

Outputs `media/hls/videoNN/master.m3u8` + 6-second `.ts` segments, and
`media/thumbnails/videoNN.jpg` (extracted at second 5 if no thumbnail exists).

### 3. Deploy

```bash
./setup.sh
```

Creates the CloudFormation stack `streamflix-proto`, uploads the web client,
thumbnails and HLS files to S3 (with the correct content types), and seeds the
`memberships` table. Prints the CloudFront URL and the API URL. Re-running it
updates the stack and re-uploads the files.

> On AWS, the CloudFront distribution takes 5–15 minutes to be created; do not cancel
> the script while it waits for the stack.

**What gets deployed:** `infrastructure/template.yaml` is an AWS CloudFormation template.
`setup.sh` packages the Lambda code (`aws cloudformation package`, using an artifacts
bucket `streamflix-artifacts-<accountId>`), deploys the stack, and then uploads the
files — CloudFormation creates the resources but does not upload content.

### 4. Open the web UI

Navigate to the `Web UI` URL printed by `setup.sh` (`https://<distribution>.cloudfront.net`).

- Select a test user in the top-right selector.
- Click a title to start streaming.
- Closing the player sends the end-session request (with the % watched).

If the page does not load right after deploying, wait a few minutes (CloudFront
propagation) and reload with Ctrl+Shift+R. Open the browser DevTools → **Network** tab
while playing to see `master.m3u8` and the `segmentNNN.ts` files streamed from CloudFront.

### 5. Run the automated test

```bash
python3 client/test_flow.py
```

Runs 6 numbered steps and prints `[PASS]` / `[FAIL]` for each:

1. `user-standard` starts `video01` → 200 + `sessionId` + `manifestUrl`
2. GET of the manifest through CloudFront → 200 and `#EXTM3U`
3. `user-basic` opens 2 sessions → second one returns 409 (screen limit)
4. `user-inactive` → 403 (inactive membership)
5. End the session from step 1 with 80 % watched → 200
6. The session in DynamoDB has `status=ENDED` and `percentWatched=80`

### 6. Inspect the deployed resources

In the AWS Console (select your home region, e.g. **US East (Ohio)**):

- **CloudFormation → Stacks → `streamflix-proto`**
  - **Resources**: every resource created by the template, with links to each console.
  - **Events**: creation history. **Outputs**: CloudFront URL, API URL, bucket name.
- **DynamoDB → Tables → `streamflix-proto-sessions` → Explore table items**: recorded sessions.
- **Lambda → `streamflix-proto-playback` → Monitor**: invocations and CloudWatch logs.
- **CloudFront** and **IAM** are global services (no region): the distribution and the
  Lambda role appear there.

From the terminal:

```bash
aws cloudformation describe-stack-resources --stack-name streamflix-proto \
  --query "StackResources[].[LogicalResourceId,ResourceType,ResourceStatus]" --output table
```

> Resource Explorer also lists AWS default resources that exist in every account
> (default VPC, subnets, security groups, MemoryDB/ElastiCache defaults, Athena
> `AwsDataCatalog`, X-Ray group). They are not part of this prototype and cost nothing.
> Filter by `tag:aws:cloudformation:stack-name=streamflix-proto` to see only the stack.

### 7. Tear down

```bash
./teardown.sh
```

Empties the S3 buckets and deletes the CloudFormation stack. Two items created outside
the stack may remain (negligible cost): the artifacts bucket
`streamflix-artifacts-<accountId>` and the log group `/aws/lambda/streamflix-proto-playback`.
Delete them manually for a clean account.

---

## Run locally with Floci

[Floci](https://github.com/floci-io/floci) emulates AWS locally (no account, no cost).

```bash
# 1. Start Floci (the Docker socket is required to run the Lambda)
docker run -d --name floci -p 4566:4566 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  floci/floci:latest

# 2. Point the AWS CLI and SDK at Floci (repeat in every new terminal)
export AWS_ENDPOINT_URL=http://localhost:4566
export AWS_ACCESS_KEY_ID=test
export AWS_SECRET_ACCESS_KEY=test
export AWS_DEFAULT_REGION=us-east-1

# 3. Safety check: must print account 000000000000 (otherwise you are on real AWS)
aws sts get-caller-identity

# 4. Deploy and test (same commands as above)
./setup.sh
python3 client/test_flow.py

# 5. Clean up
./teardown.sh
docker stop floci && docker rm floci
```

Notes for local mode:

- **API URL:** Floci exposes HTTP APIs at
  `http://<apiId>.execute-api.localhost.floci.io:4566`. `setup.sh` and `test_flow.py`
  switch to this URL automatically when `AWS_ENDPOINT_URL` is set. If the hostname
  does not resolve, add it to `/etc/hosts`:
  `echo "127.0.0.1 <apiId>.execute-api.localhost.floci.io" | sudo tee -a /etc/hosts`
- **First invocation** of the Lambda can be slow (Floci pulls the Python 3.12 runtime
  image). If step 1 times out, run the test again.
- **CloudFront:** step 2 of `test_flow.py` is skipped. The browser cannot reach the
  emulated distribution, so video playback in the browser is validated on real AWS.

---

## Seed users

| userId | Plan | Status | Max screens |
|---|---|---|---|
| `user-basic` | BASIC | ACTIVE | 1 |
| `user-standard` | STANDARD | ACTIVE | 2 |
| `user-inactive` | BASIC | INACTIVE | 1 |

Sessions that are never ended (e.g. the browser is closed) stay `ACTIVE` until the
24 h TTL removes them, and count toward the user's screen limit.

## Attribution

Test films © Blender Foundation | studio.blender.org — licensed under
Creative Commons Attribution (CC-BY). They are not included in this repository.