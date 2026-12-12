# CallSight on AWS

Everything about the servers in one place. Written 2026-11-15, rewritten 2026-12-12 from the live AWS account
(read-only look) and the files in this repository. Region: Europe (Frankfurt), `eu-central-1`.

| I want to know | Read |
|---|---|
| What we have now and how it works | Sections 1–3 |
| What each code file does | Section 3 |
| How to build the same thing in a **new AWS account** | Section 4 |
| Daily use, cost, backups, removing it | Sections 5–10 |
| **The change of 2026-12-12**: what it was, what it becomes, how to switch it on | Section 11 |

Sections 1–10 describe the setup with the 30-minute schedule. Since 2026-12-12 16:24 the on-demand wake-up of section 11
runs **next to it**.

## 1. What runs where

| | Main server (always on) | GPU server (on only while it works) |
|---|---|---|
| Name in AWS | `callsight-main` | `callsight-gpu` |
| Job | Website, database, takes calls from the phone system | Turns speech into text, then analyses the text |
| AWS type | `t3.medium` (2 CPU, 4 GB), Ubuntu 24.04 | `g4dn.xlarge` (NVIDIA T4 16 GB), AWS GPU image |
| Disk | 100 GB, encrypted | 100 GB, encrypted |
| Internet address | 63.184.90.120 (fixed), https://calls.mohanadyehia.com | none |
| Private address | 10.20.1.10 (zone 1a) | 10.20.12.163 (zone 1b) |
| Programs | postgres, redis, worker, beat, api, live, caddy (HTTPS) | asr-worker (Whisper), ollama (Qwen), nlp-worker |
| Holds | database, recordings, reports, config, phone-system secret | model files; database + redis passwords |
| Started with | `docker-compose.yml` + `deploy/aws/compose.main.yml` | `deploy/aws/compose.gpu.yml` |

How a call flows today:

1. The main server takes in every call and downloads its recording, all day. The call waits as "queued".
2. AWS (a service called EventBridge Scheduler) starts the GPU server at :00 and :30, 08:00–23:30 Riyadh time,
   every day, whether calls wait or not.
3. At start the service `callsight-gpu` (`deploy/aws/gpu_run.py`) starts the three programs and asks the main
   database every 30 seconds how many calls still wait (`python -m callsight gpu-work --queue`).
4. After 2 minutes in a row with the answer 0 it powers the server off. AWS then shows "stopped": the disk is
   kept, the hourly cost ends.

Safety rules of the GPU service: a failed question never counts as 0; 10 minutes of failed questions = power off
(the main server is not reachable, nothing can be done); 3 hours = power off in any case.

The health page (admin) has the item **"أقدم مكالمة تنتظر التفريغ / التحليل"**: a warning when a call has waited more
than 90 minutes between 08:00 and 23:30. That is how missed wake-ups show. Nothing is lost: the calls are done at
the next wake-up.

**Also in the same AWS account, but not part of CallSight:** a chatbot in N. Virginia (`us-east-1`). It is not in
these files, and nothing here changes it. Its cost is on the same bill.

## 2. Who can reach what

- From the internet: only ports 80 and 443 of the main server (80 redirects to HTTPS). Port 22 only from the one
  address typed into the stack ("Setup allowed from this internet address"); empty = closed.
- Database (5432), redis (6379, with a password) and the recordings share (NFS 2049, read-only) of the main server:
  only from the GPU server. This is enforced by the AWS security group. The ports are published on the server's
  network address, so **never open them in the security group**.
- The GPU server has no internet address. Its only way out leads through the main server, which passes nothing
  on unless `sudo bash deploy/aws/setup-internet.sh on` was run (only during setup). Normal state: `off`.
- Changed from the PC setup: there the GPU services sit on a Docker network without internet. On AWS they must
  reach the main server, so that protection is replaced by "no internet address + nothing passed on". Audio and
  text still never go to an outside AI service.
- Database and redis traffic between the two servers is **not encrypted** (it stays inside the private AWS
  network). The disks of both servers are encrypted.

## 3. The code, file by file

All files are in `deploy/aws/` unless another folder is written. The PC setup (`docker compose up -d`) uses none of
them and works as before.

### 3a. `callsight.yaml`: the building plan

One text file that tells AWS which parts to create. You upload it in the AWS page **CloudFormation**; the group of
parts it creates is the **stack** `callsight`. It holds no password and no program. A simple explanation of every
field: `docs/callsight-yaml-explained.md`. On 2026-12-12 the plan running in AWS was exactly the committed file.

| Part of the file | What it creates |
|---|---|
| `Parameters` | The fields on the upload page: setup key, email, GPU yes/no, schedule on/off, … |
| `Vpc`, `InternetGateway`, `MainSubnet`, `GpuSubnet1–3`, route tables | A closed private network 10.20.0.0/16. Three places for the GPU server, one per zone |
| `MainSecurityGroup`, `GpuSecurityGroup` + rules | The firewall (section 2) |
| `SetupKey` | The public half of the setup key |
| `MainServer`, `ElasticIp` | The main server and its fixed address |
| `SnapshotRole`, `DailySnapshots` | The nightly disk copy at 03:30, the last 7 kept |
| `CostAlarm` | Email at $120 spent, and when the month is forecast above $150 (whole account) |
| `GpuServer` | The GPU server. "Power off" means stopped, never deleted |
| `WakeRole`, `WakeSchedule` | The :00 / :30 wake-up and its permission (start this one server, nothing else) |
| `Outputs` | The addresses and the GPU server's id, shown after creation |

### 3b. Main server

| File | What it does |
|---|---|
| `install-main.sh` | Once, on the empty server: installs Docker and the file-sharing service, makes the folders `/srv/callsight/audio`, `reports`, `backup`, and shares recordings + `config/` **read-only** with the private network |
| `env.main.example` | Template of `/opt/callsight/.env` (passwords, phone-system keys, website name) |
| `compose.main.yml` | Added on top of `docker-compose.yml`: opens the database and redis to the private network, sets the redis password, adds HTTPS |
| `Caddyfile` | HTTPS for the website, with an automatic free certificate |
| `setup-internet.sh on / off` | The GPU server has no internet. `on` lets its downloads pass through the main server during setup or an update; normal state `off` |
| `deploy-main.sh` | Every update: copy the new code (never `.env`) → database backup → build and restart → check that the website answers |

### 3c. GPU server

| File | What it does |
|---|---|
| `install-gpu.sh` | Once: checks the graphics driver, installs the file-sharing client and the start-up service, and places the file `stay-on` so the server does not switch itself off during setup |
| `env.gpu.example` | Template of its `.env` (no phone-system secret, no AWS key) |
| `compose.gpu.yml` | The three GPU programs; reads the recordings from the main server |
| `callsight-gpu.service` | Tells Ubuntu to run `gpu_run.py` at every start |
| `gpu_run.py` | Start the programs → work until nothing waits → power off |
| `callsight/gpuwork.py` | Counts the calls that still wait (used by `gpu_run.py` and the health page) |

### 3d. GitHub buttons (`.github/workflows/`)

| File | What it does |
|---|---|
| `deploy.yml` | Every push to `main` updates the main server |
| `server-task.yml` | Actions → **Server task**: accounts, live board, retention, rating set |
| `gpu-setup.yml` | Actions → **GPU setup**: everything on the GPU server, because it can only be reached through the main server |

## 4. The same thing in a new AWS account, from zero

About half a day of work plus waiting for AWS (step 2 can take two days). Costs start at step 4.
**These steps were put together from the files and from our first setup; nobody has run them on a second account yet.**

Two things must never be active on both systems at the same time: the **phone-system login** and the
**customer-service ticket keys** (tickets could be sent twice). So they stay empty on the new server until step 8.

### Step 1: what you need ready

- The new AWS account with a payment card, and an admin user. Do not work with the root user.
- This repository, and the domain name of the website.
- From the old main server: the file `/opt/callsight/.env`. If the old data must move too: its backup folder
  (step 8 makes the final copy; it holds the database, the recordings and the reports).
- A disk snapshot is not a simple way to move: ours are encrypted with the account's default key, and AWS does not
  share those directly with another account.

### Step 2: ask AWS for the GPU server (free)

1. Top right: choose **Europe (Frankfurt)**.
2. **Service Quotas** → AWS services → **Amazon EC2** → **Running On-Demand G and VT instances** → request **4**.
   4 = one `g4dn.xlarge`. New accounts usually start with 0: then the GPU server cannot start before approval.

### Step 3: make the setup key (once, on the PC, Git Bash)

```bash
ssh-keygen -t ed25519 -f ~/.ssh/callsight_aws -N "" -C callsight-setup    # the .pub line goes into the stack
```

The other file (without `.pub`) opens both servers. Keep it on this PC only.

### Step 4: create the stack (costs start)

1. **CloudFormation** → **Create stack** → With new resources → **Upload a template file** →
   `deploy/aws/callsight.yaml`.
2. Stack name `callsight`.
3. Setup key = the line from the `.pub` file. Setup address = this PC's internet address + `/32`. Email = yours.
4. **Create the GPU server? = no**. **Wake … every 30 minutes? = off**.
5. The two "System image" values are public images of Frankfurt, so they also work in another account. Another
   **region** needs other values: `specs/2026-11-15-aws-deploy/user-steps.md`, step A3b.
6. Tick "I acknowledge … IAM resources" → Submit. Wait for **CREATE_COMPLETE**. From **Outputs** note
   **FixedAddress** (called `EIP` below).

### Step 5: install the main server

Point the website name (DNS, type A) to `EIP` first, or no HTTPS certificate is issued. While the old system must
stay reachable, use a temporary name such as `new.example.com`.

```bash
# ~/.ssh/config on the PC:
#   Host cs-main
#     HostName EIP
#     User ubuntu
#     IdentityFile ~/.ssh/callsight_aws
#   Host cs-gpu
#     HostName <GpuPrivateAddress from the Outputs, after step 7>
#     User ubuntu
#     IdentityFile ~/.ssh/callsight_aws
#     ProxyJump cs-main
ssh cs-main "sudo install -d -o ubuntu -g ubuntu /opt/callsight"
git archive HEAD | ssh cs-main "tar -x -C /opt/callsight"
ssh cs-main "sudo bash /opt/callsight/deploy/aws/install-main.sh"
# .env: copy deploy/aws/env.main.example to /opt/callsight/.env, fill it, chmod 600 (see the table).
ssh cs-main "cd /opt/callsight && sudo docker compose -f docker-compose.yml -f deploy/aws/compose.main.yml up -d --build"
```

If the PC cannot reach port 22 (it happened on our network), try another internet connection and put that address in
the stack field.

| Setting in `.env` | Value |
|---|---|
| `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `APP_SECRET` | New random values |
| `SITE_NAME` | The website name that points to this server **now** (the temporary one, if you use one) |
| `ASR_START_DATE` | The first day whose calls get a text, `YYYY-MM-DD`. **Empty = no call is ever transcribed.** With old data: the old value |
| `NLP_ENABLED` | `true` (summaries). `false` = text only |
| `YEASTAR_CLIENT_ID`, `YEASTAR_CLIENT_SECRET` | **Empty until step 8** |
| `CS_API_KEY`, `CS_USER_GUID`, `TRAINING_API_KEY` | **Leave out until step 8** (not in the template; button Server task → `link-keys` adds them) |
| `LIVE_ENABLED` | `false` until step 8 |

- Admin account: in `/opt/callsight`, `sudo docker compose -f docker-compose.yml -f deploy/aws/compose.main.yml exec api
  python -m callsight create-user NAME --role admin --generate`.
- Check from outside: only 80 and 443 answer on `EIP` (and 22 from your own address); 5432, 6379 and 2049 do not.

### Step 6: connect GitHub (automatic updates and the buttons)

1. **First remove the old server's runner** (GitHub → repository → Settings → Actions → Runners). With two runners of
   the same name, a button could run on the wrong server. The old server keeps working, but gets no updates.
2. **New self-hosted runner** → Linux x64. Run the shown commands on the new main server as user `ubuntu` in
   `/home/ubuntu/actions-runner`, with the label `callsight-main`.
3. Install it as a service: `sudo ./svc.sh install ubuntu && sudo ./svc.sh start`.

### Step 7: add the GPU server (after step 2 is approved; about $0.66 an hour while on)

1. CloudFormation → stack → Update → **Create the GPU server? = yes**. If AWS answers that the type is not available
   in the zone, choose another **Zone**: our account needed zone 2.
2. `GpuPrivateAddress` from the Outputs goes into `.github/workflows/gpu-setup.yml`, line `GPU_IP:` (today
   10.20.12.163), and into `~/.ssh/config`. Push that line to `main`, or the buttons look for the old address.
3. Install:

```bash
ssh cs-main "sudo bash /opt/callsight/deploy/aws/setup-internet.sh on"
ssh cs-gpu "sudo install -d -o ubuntu -g ubuntu /opt/callsight"
git archive HEAD | ssh cs-gpu "tar -x -C /opt/callsight"
ssh cs-gpu "sudo bash /opt/callsight/deploy/aws/install-gpu.sh"          # leaves /etc/callsight/stay-on in place
# .env: copy deploy/aws/env.gpu.example to /opt/callsight/.env, fill it, chmod 600.
#   ASR_START_DATE, ASR_MODEL and NLP_ENABLED must be the same as on the main server.
ssh cs-gpu "cd /opt/callsight && C='sudo docker compose -f deploy/aws/compose.gpu.yml --env-file .env' \
  && \$C build \
  && \$C --profile setup run --rm model-download openai/whisper-large-v3 --revision 06f233fe06e710322aca913c1bc4249a0d71fce1 --include '*.json' '*.txt' model.safetensors \
  && \$C --profile setup run --rm ollama-pull qwen2.5:7b \
  && \$C up -d"
ssh cs-main "sudo bash /opt/callsight/deploy/aws/setup-internet.sh off"
ssh cs-gpu "curl -m 5 -sI https://example.com || echo 'no internet: correct'"
```

4. Speaker split (agent / customer): with a Hugging Face account, first accept the terms of the three pyannote models.
   Then put the private setup key in the GitHub secret `GPU_SSH_KEY` and a Hugging Face
   token in `HF_TOKEN`, then Actions → GPU setup → `install-key` → `build-diarize` → `internet-off`. Delete the
   secret `GPU_SSH_KEY` afterwards.
5. The GPU server now stays on and costs money until step 8.7. If the switch-over is not the same day, stop it in EC2.

### Step 8: switch over

1. **Old server, stop new work.** Stack: **Wake … every 30 minutes? = off** (and the button `wake-off`, if section 11
   was live there). Then on the old main server, in `/opt/callsight`, with
   `C="sudo docker compose -f docker-compose.yml -f deploy/aws/compose.main.yml"`:
   - `$C --profile live stop live beat api`
   - only for a move with data: `$C exec -T worker python -m callsight backup`, then copy the folder
     `/srv/callsight/backup` to the new server
   - `$C --profile live stop` (now everything is off; the data stays on its disk)
2. **Only for a move with data, on the NEW server.** Its database holds only your tests and must be empty first. Check
   twice that you are on the new server: this deletes its database. `$C --profile live down`, then
   `sudo docker volume rm callsight_pgdata`. Then follow `docs/scale-out.md` section 3 from step 2, with
   `$C` in place of every `docker compose`.
3. **Phone system (supplier):** permit the new `EIP` under System → Network → Yeastar FQDN → API Access, **and** under
   Integrations → API → IP Restriction. Remove the old address.
4. **Website name:** point the real name (DNS) to the new `EIP`. If you used a temporary name, change `SITE_NAME` in
   `.env` to the real one.
5. Only after the supplier confirms: fill `YEASTAR_CLIENT_ID` / `YEASTAR_CLIENT_SECRET` in the new `.env` and run
   `$C up -d`. A refused login blocks all logins until `$C exec -T worker python -m callsight pbx-unblock`.
6. Buttons: Server task → `link-keys` (ticket keys, as GitHub secrets for one run), then `live-on`.
7. `ssh cs-gpu "sudo rm /etc/callsight/stay-on && sudo systemctl start callsight-gpu"`: it works, then powers off.
8. Switch the wake-up on: today the stack field **Wake … every 30 minutes? = on**; once section 11 is in use, the
   button `wake-on` instead.
9. Close the setup door: empty the stack field **Setup allowed from this internet address**.

### Step 9: check after two days

- EC2 → Snapshots: a new disk copy every night. If not: Lifecycle Manager → the policy → state must be **Enabled**.
- The health page has no red item; new calls get a text and a summary.
- Only then remove the old account's stack (section 9).

## 5. Every day

| Want | How |
|---|---|
| Start the GPU server now | EC2 → Instances → `callsight-gpu` → Instance state → Start. It powers itself off when done |
| Keep it on for a repair | `ssh cs-gpu "sudo touch /etc/callsight/stay-on"`; afterwards `sudo rm /etc/callsight/stay-on` (it then powers off within 2 quiet minutes). The schedule must be on, or start it by hand first |
| Stop the wake-ups | Update the stack: "Wake the GPU server every 30 minutes?" = off. Calls keep coming in and wait |
| How much waits | Health page, or `ssh cs-main "cd /opt/callsight && sudo docker compose exec -T api python -m callsight gpu-work"` |
| Why did it power off | `ssh cs-gpu "journalctl -u callsight-gpu -n 50"` (reasons: `idle`, `cap`, `no-answer`) |
| Update the code | `git archive HEAD \| ssh cs-main "tar -x -C /opt/callsight"`, then `up -d --build`; same for `cs-gpu` (stay-on file + download switch on while it builds) |
| Change word lists (`config/`) | Copy the file to `/opt/callsight/config/` on the main server; the GPU server reads the same folder |
| Speaker split (agent / customer), first time | In this order: Actions → GPU setup → `gpu-update` (rebuilds the image with pyannote) → `build-diarize` (downloads the 3 pinned pyannote models with the `HF_TOKEN` secret, internet off again after) → `internet-off` (check) → `ssh cs-main "cd /opt/callsight && sudo docker compose exec -T worker python -m callsight transcribe --resplit --limit 500"` (rating set first; run again for more). GPU time per call on the T4: about 35 s (Whisper with word times + pyannote; 30 gold calls in ~18 min, 2026-11-22) |
| First-speaker check (page "من يتكلم أولاً") | Actions → GPU setup → `goldset-pick` (once: picks + cuts 30 calls that already have the speaker split, on the main server; refuses if a gold set exists). The admin fills the page; score after every row |
| Deleting old calls (90 days, PDPL) | Actions → Server task → `retention-check` (counts only, deletes nothing; saves the old weeks' / months' KPI numbers) → the admin checks the counts → `retention-on` (from the next night 04:30 it really deletes). Stop: `retention-off`. Rules: `config/retention.yaml`, decisions: `docs/legal-decisions.md` |
| Turn the speaker split off | `DIARIZATION=off` in `/opt/callsight/.env` on the GPU server, then `up -d asr-worker`; transcripts are saved as before |

Stack updates: never change the two "System image" fields or the setup key afterwards. A new value there makes
CloudFormation **replace the server** (its disk is deleted). Also leave these alone while the GPU server exists: **Zone**
(replaces it), **Create the GPU server? = no** (deletes it), **Main / GPU instance type** (stops the server for a while).
Safe to change: setup address, email, schedule on/off.

## 5b. Automatic update from GitHub

- Repository (private): `HondaAbuElNaga/callsight`. It must stay private: anyone who can push to `main` can run
  commands on the server.
- Every push to `main` runs `.github/workflows/deploy.yml` on the runner `callsight-main`, which is installed on
  the main server (`/home/ubuntu/actions-runner`, a systemd service). The runner connects out to GitHub; no port
  is opened for it.
- It runs `deploy/aws/deploy-main.sh`: copy the code to `/opt/callsight` (never `.env`), database dump, build and
  restart, then check that the web page answers. A failed run is red in the repository's **Actions** tab.
- So: run the tests first and push to `main` only what should go live. Other branches do not deploy by themselves, but
  anyone who may push **any** branch could add a workflow that runs on the server. Give write access to nobody else.
- Not covered: `.env` changes (edit on the server, then `up -d`) and the GPU server.

## 6. Cost

From the AWS bill, before 15% tax:

| Part | A day | A month (30 days) |
|---|---|---|
| GPU server, average 4.3 hours a day × $0.658 | $2.85 | ≈ $86 |
| Main server `t3.medium` | $1.15 | ≈ $35 |
| Disks (2 × 100 GB), disk copies and other EC2 extras | $0.66 | ≈ $20 |
| Fixed address | $0.12 | ≈ $4 |
| **CallSight** | **≈ $4.80** | **≈ $143** (≈ $165 with tax) |

GPU hours: measured 2026-11-16 → 2026-12-11 without 2026-12-02 (account suspended): 1.5 hours on a Friday, up to
6.9 on the busiest day. A wake-up with nothing to do costs about 3 minutes (≈ $0.03).

The first estimate was $113 a month; the GPU server works more hours than expected. On 2026-12-12 AWS forecast about
$194 for December for the **whole account** (CallSight + chatbot + tax), above the $150 alarm.

## 7. Backups on AWS

- The nightly `callsight backup` (01:30) writes to `/srv/callsight/backup` on the same disk, as on the PC. It helps
  when data was deleted by mistake.
- AWS takes a snapshot of the whole main disk every day at 03:30 Riyadh time (it can take up to an hour to show) and
  keeps 7 (EC2 → Elastic Block Store → Snapshots). This is the copy that survives a broken server. It is in the same
  AWS account and region.
- **It stopped once:** from 2026-12-02 to 2026-12-12 there was no snapshot. The policy went to state "Error" on the day
  the account was suspended and did not come back by itself. Switched on again 2026-12-12. After any account
  problem look at EC2 → Lifecycle Manager: the state must be **Enabled**.
- **If the disk or its data is broken** (the server itself still shows "Running"): EC2 → Instances → `callsight-main` → Actions → Monitor and troubleshoot
  → **Replace root volume** → Snapshot → the newest one from before the problem. Do **not** tick "Delete replaced root
  volume". The server restarts and keeps its address; everything after that snapshot is missing. Not tested yet.
  If the server itself was deleted, this does not work: build a new one (section 4) with the data of a snapshot.
- `.env` is inside the disk snapshot, but keep your own copy too (see `docs/scale-out.md`, section 1).
- The GPU server has no backup: it holds nothing that cannot be downloaded again.

## 8. Going back to the PC

1. Stack: "Wake the GPU server every 30 minutes?" = off, and the button `wake-off` if section 11 is in use. On the main
   server: `docker compose ... --profile live stop` (without the profile, `live` keeps its phone-system login).
2. On the PC: `docker compose up -d`, then the asr / live profiles as before. In the PC's `.env`,
   `YEASTAR_BASE_URL` stays the office address. Ask the supplier to remove the AWS address from the permit list.
3. AWS started empty, so the calls made while AWS was live exist only there. To keep them, restore an AWS database
   dump on the PC (`docs/scale-out.md`, section 3) and copy `/srv/callsight/audio`.

## 9. Remove everything (stops all cost)

1. EC2 → Instances → `callsight-main` → Actions → Instance settings → Change termination protection → off.
2. CloudFormation → the stack → Delete.
3. EC2 → Snapshots: delete the remaining `callsight` snapshots (they are kept on purpose when the stack goes).

## 10. What was verified, what is open, known risks (updated 2026-11-18)

**Verified on the real servers (2026-11-15 / 16):** stack CREATE_COMPLETE (main), UPDATE_COMPLETE with the GPU part
(zone 2: zone 1 had no g4dn.xlarge); the AWS GPU image runs Docker with the NVIDIA runtime (Tesla T4); Whisper
large-v3 ≈ 0.1× real time (508 s call → 56 s) side by side with qwen2.5:7b; the live board through
`sstli.ras.yeastar.com` (on since 2026-11-15, team-only since 2026-11-16); wake-up every 30 min (19:30 run finished
the queue).

**Still to check (AWS tasks 15, 17):** the GPU server state is `stopped` after an idle cycle; from outside only
80/443 answer on 63.184.90.120; after 7 days: transcript delay and the real bill.

**Rules of operation:**
- One GitHub runner on the main server: jobs of Deploy, Server task and GPU setup run one at a time. GitHub keeps
  only ONE waiting run per workflow group: a second waiting run cancels the first, so check each run finished.
- A deploy updates the main server only. After a change to code the GPU runs (transcription, analysis), run
  GPU setup → `gpu-update` (refuses unless started from `main`).
- `gpu-cmd` logs are kept 90 days: never print the GPU `.env` (the task refuses `.env`, `env`, `compose config`).

**Known and accepted risk:** the GPU server talks to Postgres and Redis on the main server without TLS. Both run
only inside the private network (10.20.0.0/16), the ports are open only to the GPU server's security group, the
GPU server has no internet (except during a build), and Redis has a password. Whoever could read that traffic
would already be inside our AWS account. Revisit if a third server or another network is added.

## 11. The change of 2026-12-12: start the GPU server on demand

**State 2026-12-12: steps 1–5 of 11d done, both ways run together.** The schedule stays on for now: the server's own
figure for the last 7 days is a median of 4.9 minutes from hang-up to text (longest 99; 396 calls, text
only, calls whose recording came over an hour late are not counted). With the schedule off, the first
20-minute rule would have made many calls slower, so the wait was lowered to **5 minutes** the same day (reasons in 11b).
Next: see a few real starts by the main server in `wake-log`, then step 7.

### 11a. The problem

Measured 2026-12-06 → 2026-12-11 in the AWS log: 22 wake-ups did not happen at all.

| Cause | Wake-ups lost | Why |
|---|---|---|
| `InsufficientInstanceCapacity` | 13 | AWS had no free GPU server. The schedule tries again for up to 15 minutes, then gives up until the next :00 / :30 |
| `VcpuLimitExceeded` | 9 | Our limit is one GPU server. Most likely ours was still powering off from the last run. The schedule does not try again at all |

Also, the schedule starts the server 32 times a day even when no call waits. That is about $1 on a quiet day.

### 11b. Before and after

| | Now (live) | After the change |
|---|---|---|
| Who starts the GPU server | An AWS clock, at :00 and :30 | The main server, when calls wait |
| When | 32 times a day, needed or not | The oldest call has waited 5 minutes. From 23:30: any waiting call (last look about 23:42) |
| How often it looks | Every 30 minutes | Every 3 minutes, 08:00–23:45 Riyadh time |
| AWS refuses | Gives up (see above) | Tries again 3 minutes later, until it works |
| Normal wait before work starts | 0–30 minutes | About 5–10 minutes |
| A day without calls | About $1 | $0 |
| Who switches it off | `gpu_run.py` on the GPU server | The same, unchanged |

**Why 5 minutes?** Every start costs about 3 empty minutes, and calls come in groups, so a short wait lets one start serve
several calls. Once the server is on, new calls are done at once. There are at least 10 minutes between two starts.

A simulation of one week (395 calls, our real number; assumed call times, so trust the order more than the figures):

| | 9 of 10 calls have their text within | GPU running cost a month |
|---|---|---|
| Schedule only | 21–32 min | $90–125 |
| Schedule + on demand, 20 min | 20–25 min | $90–125 |
| On demand only, 20 min | 24–26 min | $55–100 |
| **On demand only, 5 min** | **9–12 min** | **$70–135** |

The expensive end is a day with calls spread evenly: one every 15 minutes costs about $2.50 a day more than the schedule.
With a call every 5 minutes the server stays on nearly all day (about $10) in both ways. If the real cost is too high,
raise `WAIT_MIN` in `gpu_wake.py` to 10.

**What this does not protect against:** if a program on the GPU server is broken and the calls never finish, the server
runs up to 3 hours, powers off and is started again. That could cost about $10 a day until someone notices. The old
schedule has the same weakness. The sign is the warning for waiting calls on the health page.

**What it does not solve:** when AWS has no free GPU server for hours, we still wait. If that comes back, the next step
is a second, sleeping GPU server in another zone (≈ $10 a month for its disk).

**Cost, honestly:** quiet days get cheaper, up to about $1 a day; busy days depend on how the calls are spread. While both
ways run together the cost is higher than with either one alone.

### 11c. What changes in the code

| File | New or changed | What it does |
|---|---|---|
| `deploy/aws/gpu_wake.py` | new | The decision: how many calls wait, since when, start or not. Understands the AWS refusals |
| `deploy/aws/callsight-gpu-wake.service`, `.timer` | new | Run `gpu_wake.py` every 3 minutes on the main server |
| `deploy/aws/install-gpu-wake.sh on / off / status` | new | The switch. `on` first tests the AWS permission and changes nothing when the test fails |
| `callsight/gpuwork.py`, `callsight/cli.py` | changed | `gpu-work --oldest` prints "calls minutes", for example `3 24`. The old answers stay as they were |
| `.github/workflows/gpu-setup.yml` | changed | Three buttons: `wake-on`, `wake-off`, `wake-log` |
| `deploy/aws/callsight.yaml` | changed | Below |
| `tests/test_gpu_wake.py`, `tests/test_gpu_work.py` | new / changed | Tests with a fake AWS |

In `callsight.yaml`:

| Part | Before | After |
|---|---|---|
| `MainRole`, `MainProfile`, `MainMayStartGpu` | not there | A permission for the main server: **start this one GPU server**. It cannot stop, delete or create anything. No AWS key is stored |
| `MainServer` → `IamInstanceProfile` | none | Uses that permission |
| `MainServer` → `MetadataOptions` hop limit | 2 | 1: only the server itself can use the permission, not the website's container |
| `WakeSchedule` | on | Stays in the file, switched off at the end. It is the way back |

AWS lists both changes of `MainServer` as "no interruption": no restart, same disk, same address.

### 11d. Switching it on, in order

1. **Claude:** push the code to `main` after the user's OK. The main server updates itself; nothing wakes differently yet.
2. **User:** CloudFormation → `callsight` → **Update stack** → **Create a change set** → Replace existing template →
   upload `deploy/aws/callsight.yaml` → Next. **Change no field** → Next → tick "I acknowledge…" → create it, and
   **do not execute it yet**.
3. **Check the list of changes before executing.** Expected: `MainRole`, `MainProfile`, `MainMayStartGpu` = Add;
   `MainServer` = Modify with Replacement = **False**. If `MainServer` or `GpuServer` says Replacement **True or Conditional**:
   **stop** and delete the change set. (It could mean a new, empty server.) Claude can read the list too: say "check it".
4. **User:** Execute change set → wait for **UPDATE_COMPLETE**. Claude then checks that the hop limit is 1.
5. GitHub → Actions → GPU setup → `wake-on`, value = the GPU server's id (stack Outputs, `GpuServerId`; today
   `i-04bf99c6db7a72d88`).
6. Both ways run together for one working day. Look at `wake-log`: a line "GPU server started" must appear.
7. **User:** update the stack, change only **Wake the GPU server every 30 minutes? = off**.
8. After 7 days compare with 11a: lost wake-ups, longest wait on the health page, GPU hours per day.

### 11e. Way back

1. Stack: **Wake the GPU server every 30 minutes? = on**.
2. Actions → GPU setup → `wake-off`.

The order matters: with both off, nothing starts the GPU server. The calls would wait (nothing is lost) and the health
page would warn after 90 minutes.

Good to know once the schedule is off:

- The GPU server no longer wakes at fixed times. Before a button that needs it (`gpu-update`, `build-diarize`, …), start
  it by hand: EC2 → Instances → `callsight-gpu` → Instance state → Start.
- `NLP_ENABLED` and `ASR_MODEL` must be the same on both servers, and after a change in how waiting calls are counted run
  `gpu-update`. Otherwise the main server sees work, the GPU server sees none, and it is started again and again.
- If `callsight-gpu-wake.service` or `.timer` changes, press `wake-on` again. `gpu_wake.py` itself updates with a push.

### 11f. Reading the log (`wake-log`)

| Line | Meaning |
|---|---|
| `GPU server started: 4 waiting, oldest 6 min` | Normal |
| `not started (…): AWS has no free GPU server right now […]; next try in 3 minutes` | AWS is short of servers. Wait |
| `not started (…): the GPU server is probably still powering off […]` | Normal, works at the next try |
| `active` / `inactive` (first line) | The on-demand wake-up is on / off |
| `not started (…): NoCredentialsError` or `UnauthorizedOperation` | The permission is missing: stack update not done, or undone |
| `not started (…): ConnectTimeoutError` or `ReadTimeoutError` | AWS did not answer. Next try after 10 minutes, in case it did start |
| `work left unknown (is the worker running?)` | The main server's `worker` does not answer. Normal for a few minutes during an update |
| nothing at all | No call waited 5 minutes, the GPU server was already on or started less than 10 minutes ago, or it is night |
