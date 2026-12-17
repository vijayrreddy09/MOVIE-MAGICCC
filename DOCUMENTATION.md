# Movie Magic — Cloud-Based Movie Ticket Booking Web Application

## 1. Project Overview

**Movie Magic** is a cloud-native movie ticket booking web application built with **Python Flask** and **AWS Boto3**. Users can register, sign in, experience a real-time 3D WebGL theater opening intro (**"WELCOME TO CINEMA"**) and a post-login 3D holographic celebration stage (**"WELCOME TO MOVIE MAGIC"**), search movies by location, genre, or keyword, view live seat availability on an interactive 3D auditorium seat map, book tickets, and receive automated email confirmations via **Amazon SNS**.

### Cloud Architecture

```
[User Browser]
      │  HTTPS / HTTP (Port 80)
      ▼
[Nginx Reverse Proxy] (Amazon EC2)
      │  proxy_pass 127.0.0.1:8000
      ▼
[Gunicorn WSGI Server] ──► [Flask Application (app.py + Boto3)]
                                  │
                    ┌─────────────┼─────────────┐
                    ▼             ▼             ▼
           [AWS IAM Role]  [Amazon DynamoDB]  [Amazon SNS]
         (EC2 Instance     (Users, Movies,   (Email Ticket
            Profile)         Bookings)       Confirmations)
```

---

## 2. Project Folder Structure

This project strictly keeps all Python backend logic inside `app.py`, all frontend HTML/CSS/JS inside `templates/`, and uses **no separate `static/` folder**:

```text
MOVIE MAGICCC/
├── app.py                   # Complete Flask backend + Boto3 DynamoDB & SNS integration
├── requirements.txt         # Python dependencies (Flask, boto3, gunicorn, Werkzeug, python-dotenv)
├── DOCUMENTATION.md         # Complete AWS, DynamoDB, IAM, SNS & EC2 hosting guide
└── templates/
    ├── base.html            # Shared dark-obsidian & gold glassmorphic layout + 3D particle canvas
    ├── intro.html           # 3D WebGL Theater Intro ("WELCOME TO CINEMA" on curved 3D screen)
    ├── login.html           # 3D interactive tilt Sign-In page
    ├── register.html        # Registration page with city preference & SNS email opt-in
    ├── welcome.html         # Post-login 3D celebration stage ("WELCOME TO MOVIE MAGIC")
    ├── movies.html          # Search & filter movies by location, genre & keyword
    ├── book.html            # Interactive 3D perspective auditorium seat selector & checkout
    ├── confirmation.html    # 3D metallic digital ticket pass + SNS notification status
    └── bookings.html        # User's booking history fetched from Amazon DynamoDB
```

---

## 3. DynamoDB Database Design

Movie Magic uses **3 dedicated Amazon DynamoDB tables** with simple, beginner-friendly partition keys (no mandatory GSIs required):

| # | Table Name | Partition Key | Type | Purpose |
|---|---|---|---|---|
| 1 | `MovieMagic_Users` | `email` | String (`S`) | Stores registered user accounts, hashed passwords (`Werkzeug` PBKDF2), and preferred city. |
| 2 | `MovieMagic_Movies` | `movie_id` | String (`S`) | Stores movie metadata, location, theater name, showtimes, ticket price, and `booked_seats` map per showtime. |
| 3 | `MovieMagic_Bookings` | `booking_id` | String (`S`) | Stores confirmed ticket reservations, selected seats, total paid, timestamp, and SNS dispatch status. |

### Table Schemas (Sample Items)

#### 1) `MovieMagic_Users` (Partition Key: `email`)
- `email` (String, PK): `"viewer@example.com"`
- `user_id` (String): `"usr_a1b2c3d4e5"`
- `full_name` (String): `"Aarav Sharma"`
- `password_hash` (String): `"scrypt:..."`
- `phone` (String): `"+91 98765 43210"`
- `preferred_location` (String): `"Mumbai"`
- `created_at` (String): `"2026-12-17T06:00:00+00:00"`

#### 2) `MovieMagic_Movies` (Partition Key: `movie_id`)
- `movie_id` (String, PK): `"mov_celestial_01"`
- `title` (String): `"Celestial Horizon: Eclipse"`
- `genre` (String): `"Sci-Fi"`
- `location` (String): `"Mumbai"`
- `theater_name` (String): `"Movie Magic IMAX Dome, Lower Parel"`
- `showtimes` (List): `["10:30 AM", "02:15 PM", "06:45 PM", "10:15 PM"]`
- `price` (Number): `350`
- `booked_seats` (Map): `{"10:30 AM": ["C4", "C5"], "06:45 PM": ["D5", "D6"]}`

> **Auto-Seeding:** When `MovieMagic_Movies` exists in DynamoDB and is empty, `app.py` automatically seeds 8 curated movies on startup!

#### 3) `MovieMagic_Bookings` (Partition Key: `booking_id`)
- `booking_id` (String, PK): `"MM-20261217-9A4F2C"`
- `user_email` (String): `"viewer@example.com"`
- `user_name` (String): `"Aarav Sharma"`
- `movie_id` (String): `"mov_celestial_01"`
- `movie_title` (String): `"Celestial Horizon: Eclipse"`
- `theater_name` (String): `"Movie Magic IMAX Dome, Lower Parel"`
- `location` (String): `"Mumbai"`
- `showtime` (String): `"06:45 PM"`
- `seats` (List): `["E5", "E6"]`
- `total_amount` (Number): `1120`
- `status` (String): `"CONFIRMED"`
- `sns_notified` (Boolean): `true`
- `created_at` (String): `"2026-12-17T06:15:00+00:00"`

---

### How to Create the DynamoDB Tables Manually in AWS Console

1. Sign in to the **AWS Management Console** and select your target region (e.g., `us-east-1` or `ap-south-1`).
2. Search for **DynamoDB** and open the DynamoDB dashboard.
3. Click **Create table** and create each of the 3 tables:
   - **Table 1:**
     - Table name: `MovieMagic_Users`
     - Partition key: `email` (Type: **String**)
     - Leave Sort key empty.
     - Table settings: **Default settings** (On-demand or Free-tier provisioned capacity).
     - Click **Create table**.
   - **Table 2:**
     - Table name: `MovieMagic_Movies`
     - Partition key: `movie_id` (Type: **String**)
     - Click **Create table**.
   - **Table 3:**
     - Table name: `MovieMagic_Bookings`
     - Partition key: `booking_id` (Type: **String**)
     - Click **Create table**.
4. Wait until all 3 tables show status **Active**.

---

## 4. Amazon SNS Setup (Email Booking Confirmations)

1. Open **Amazon SNS** in the AWS Management Console (same region as DynamoDB).
2. Click **Topics** -> **Create topic**.
3. Choose **Standard** (FIFO topics do not support email subscriptions).
4. Set Name to `MovieMagicBookingAlerts` and click **Create topic**.
5. Copy the **Topic ARN** (e.g., `arn:aws:sns:us-east-1:123456789012:MovieMagicBookingAlerts`).
6. Click **Create subscription**:
   - **Topic ARN**: select `MovieMagicBookingAlerts`
   - **Protocol**: `Email`
   - **Endpoint**: enter your email address
   - Click **Create subscription**.
7. Open your email inbox and click **Confirm subscription** in the AWS Notification email.

---

## 5. AWS IAM Role Setup (Least-Privilege Security)

Never hardcode AWS Access Keys (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`) in code. Instead, attach an IAM Role directly to your EC2 instance.

1. Open **IAM** -> **Policies** -> **Create policy** -> **JSON**.
2. Paste the least-privilege policy below (replace `<REGION>`, `<ACCOUNT_ID>` with your values):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "MovieMagicDynamoDBAccess",
      "Effect": "Allow",
      "Action": [
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:UpdateItem",
        "dynamodb:Scan",
        "dynamodb:Query",
        "dynamodb:DescribeTable"
      ],
      "Resource": [
        "arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/MovieMagic_Users",
        "arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/MovieMagic_Movies",
        "arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/MovieMagic_Bookings"
      ]
    },
    {
      "Sid": "MovieMagicSNSPublishAndSubscribe",
      "Effect": "Allow",
      "Action": [
        "sns:Publish",
        "sns:Subscribe"
      ],
      "Resource": "arn:aws:sns:<REGION>:<ACCOUNT_ID>:MovieMagicBookingAlerts"
    }
  ]
}
```

3. Name the policy `MovieMagicAppPolicy` and click **Create policy**.
4. Go to **IAM** -> **Roles** -> **Create role**:
   - Trusted entity type: **AWS service**
   - Use case: **EC2**
   - Attach `MovieMagicAppPolicy`
   - Role name: `MovieMagicEC2Role`
5. Attach `MovieMagicEC2Role` to your EC2 instance (**Actions -> Security -> Modify IAM role**).

---

## 6. Local Development & Testing

You can run Movie Magic locally right away (without AWS credentials, it automatically runs in **Local Preview Mode** so you can test the 3D animations, registration, login, seat map, and bookings immediately; when AWS credentials + DynamoDB tables are present, it automatically switches to **AWS Cloud Mode**).

```bash
# 1. Create and activate virtual environment
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
# Linux/macOS:
# source venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run the Flask server
python app.py
```

Open your browser to: `http://127.0.0.1:5000`

---

## 7. Hosting & Deployment on Amazon EC2 (Gunicorn + Nginx)

Follow these steps to host **Movie Magic** publicly on **Amazon EC2 (Ubuntu 24.04 / 22.04 LTS)**:

### Step A: Launch EC2 Instance
1. Open **EC2** -> **Launch instance**.
2. Name: `movie-magic-server`
3. AMI: **Ubuntu Server 24.04 LTS** (Free tier eligible `t2.micro` or `t3.micro`).
4. Key pair: Create or select your `.pem` key pair.
5. Security Group Inbound Rules:
   - `SSH (22)` from Your IP
   - `HTTP (80)` from `0.0.0.0/0`
   - `HTTPS (443)` from `0.0.0.0/0` (optional for SSL)
6. Under **Advanced details -> IAM instance profile**, select `MovieMagicEC2Role`.
7. Launch the instance and note its **Public IPv4 address**.

### Step B: Install Python, Gunicorn & Nginx on EC2
SSH into your EC2 instance:

```bash
ssh -i "your-key.pem" ubuntu@<EC2-PUBLIC-IP>
```

Install system packages and set up the project:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3-pip python3-venv nginx git

# Upload or clone your project into /home/ubuntu/movie-magic
cd /home/ubuntu/movie-magic
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### Step C: Configure Environment Variables
Create `/home/ubuntu/movie-magic/.env`:

```ini
FLASK_SECRET_KEY=replace-with-a-long-random-secret-key
AWS_REGION=us-east-1
DYNAMODB_USERS_TABLE=MovieMagic_Users
DYNAMODB_MOVIES_TABLE=MovieMagic_Movies
DYNAMODB_BOOKINGS_TABLE=MovieMagic_Bookings
SNS_TOPIC_ARN=arn:aws:sns:us-east-1:123456789012:MovieMagicBookingAlerts
SNS_AUTO_SUBSCRIBE=true
FORCE_AWS=true
FLASK_DEBUG=false
```

Test Gunicorn manually:

```bash
source /home/ubuntu/movie-magic/venv/bin/activate
gunicorn --workers 3 --bind 127.0.0.1:8000 app:app
```

### Step D: Create a Systemd Service (Auto-Start on Boot)
Create `/etc/systemd/system/moviemagic.service`:

```ini
[Unit]
Description=Gunicorn instance to serve Movie Magic Flask app
After=network.target

[Service]
User=ubuntu
Group=www-data
WorkingDirectory=/home/ubuntu/movie-magic
EnvironmentFile=/home/ubuntu/movie-magic/.env
ExecStart=/home/ubuntu/movie-magic/venv/bin/gunicorn --workers 3 --bind 127.0.0.1:8000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
```

Enable and start the service:

```bash
sudo systemctl daemon-reload
sudo systemctl start moviemagic
sudo systemctl enable moviemagic
sudo systemctl status moviemagic
```

### Step E: Configure Nginx Reverse Proxy
Create `/etc/nginx/sites-available/moviemagic`:

```nginx
server {
    listen 80;
    server_name _;

    location / {
        include proxy_params;
        proxy_pass http://127.0.0.1:8000;
    }
}
```

Enable the site and restart Nginx:

```bash
sudo ln -s /etc/nginx/sites-available/moviemagic /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl restart nginx
```

Your hosted Movie Magic app is now live at:
`http://<EC2-PUBLIC-IP>/`

---

## 8. End-to-End Testing Checklist

1. **Health Check**: Visit `http://<HOST>/health` -> Verify `"status": "healthy"`, `"aws_connected": true`, and `"mode": "aws-cloud"`.
2. **3D Opening Intro**: Visit `/` -> Verify the 3D theater curtains open to reveal the curved cinema screen presenting **"WELCOME TO CINEMA"**.
3. **Registration**: Visit `/register` -> Create a new user -> Confirm user appears in `MovieMagic_Users` in DynamoDB.
4. **Login & Post-Login 3D Stage**: Visit `/login` -> Sign in -> Verify automatic redirect to `/welcome` showing the 3D animated **"WELCOME TO MOVIE MAGIC"** stage.
5. **Search & Filter**: Visit `/movies` -> Filter by City (`Mumbai`, `Bengaluru`, etc.) and Genre (`Sci-Fi`, `Thriller`, etc.).
6. **Seat Availability & Booking**: Open `/book/mov_celestial_01`, pick available seats, and click **Confirm & Book Tickets**.
7. **DynamoDB & SNS Verification**:
   - Confirm booked seats become disabled (`booked`) on reload.
   - Confirm booking item appears in `MovieMagic_Bookings`.
   - Confirm confirmation email arrives from **Amazon SNS**.
