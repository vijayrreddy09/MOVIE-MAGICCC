"""
Movie Magic - Cloud-Based Movie Ticket Booking Web Application
==============================================================
Backend built with Python Flask and AWS Boto3.

AWS Services Integrated:
  1. Amazon DynamoDB : Persistent NoSQL storage for Users, Movies, and Bookings.
  2. Amazon SNS      : Email notifications for booking confirmations & alerts.
  3. AWS IAM         : Uses EC2 Instance Profile / default credential chain (no hardcoded keys).
  4. Amazon EC2      : Production-ready WSGI entrypoint (`app:app`) for Gunicorn + Nginx.
"""

import logging
import os
import threading
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from functools import wraps

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
from dotenv import load_dotenv
from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

# Load optional .env configuration for local development
load_dotenv()

# ---------------------------------------------------------------------------
# Application Configuration
# ---------------------------------------------------------------------------
app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "movie-magic-ultra-secret-dev-key-change-in-prod")

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
USERS_TABLE_NAME = os.environ.get("DYNAMODB_USERS_TABLE", "MovieMagic_Users")
MOVIES_TABLE_NAME = os.environ.get("DYNAMODB_MOVIES_TABLE", "MovieMagic_Movies")
BOOKINGS_TABLE_NAME = os.environ.get("DYNAMODB_BOOKINGS_TABLE", "MovieMagic_Bookings")
SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "").strip()
SNS_AUTO_SUBSCRIBE = os.environ.get("SNS_AUTO_SUBSCRIBE", "false").lower() == "true"

# Set FORCE_AWS=true in production to disable local preview fallback
FORCE_AWS = os.environ.get("FORCE_AWS", "false").lower() == "true"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("movie_magic")

# ---------------------------------------------------------------------------
# Seat Map Constants
# ---------------------------------------------------------------------------
SEAT_ROWS = ["A", "B", "C", "D", "E", "F"]
SEATS_PER_ROW = 10
ROW_TIERS = {
    "A": {"tier": "Classic", "multiplier": 1.0},
    "B": {"tier": "Classic", "multiplier": 1.0},
    "C": {"tier": "Executive", "multiplier": 1.25},
    "D": {"tier": "Executive", "multiplier": 1.25},
    "E": {"tier": "Royal Gold", "multiplier": 1.6},
    "F": {"tier": "Royal Gold", "multiplier": 1.6},
}

# ---------------------------------------------------------------------------
# Sample Catalog Seed Data (Automatically populates empty DB)
# ---------------------------------------------------------------------------
SEED_MOVIES = [
    {
        "movie_id": "mov_celestial_01",
        "title": "Celestial Horizon: Eclipse",
        "genre": "Sci-Fi",
        "location": "Mumbai",
        "theater_name": "Movie Magic IMAX Dome, Lower Parel",
        "showtimes": ["10:30 AM", "02:15 PM", "06:45 PM", "10:15 PM"],
        "price": 350,
        "duration": "2h 38m",
        "rating": "9.2",
        "certificate": "UA",
        "language": "English / IMAX 3D",
        "format": "IMAX Laser 3D",
        "accent_color": "#f5c542",
        "secondary_color": "#00e5ff",
        "tagline": "Beyond the event horizon, time bends to light.",
        "description": (
            "An orbital expedition discovers a crystalline singularity echoing memories "
            "from Earth's future. Engineered for giant curved IMAX laser projection."
        ),
        "booked_seats": {
            "10:30 AM": ["C4", "C5", "D5", "E6"],
            "02:15 PM": ["B3", "B4", "E4", "E5", "F5"],
            "06:45 PM": ["C5", "C6", "D4", "D5", "D6", "E5", "E6", "F4"],
            "10:15 PM": ["A5", "D3", "D4"],
        },
    },
    {
        "movie_id": "mov_velvet_02",
        "title": "Velvet Mirage",
        "genre": "Thriller",
        "location": "Bengaluru",
        "theater_name": "Movie Magic Luxe Atmos, Indiranagar",
        "showtimes": ["11:15 AM", "03:30 PM", "07:15 PM", "10:45 PM"],
        "price": 320,
        "duration": "2h 14m",
        "rating": "8.9",
        "certificate": "UA",
        "language": "English / Hindi",
        "format": "Dolby Atmos 4K",
        "accent_color": "#ff2e93",
        "secondary_color": "#7b2cbf",
        "tagline": "Every alibi is a reflection in broken glass.",
        "description": (
            "A master illusionist framed inside a neon-soaked metropolis has 90 minutes "
            "to reverse-engineer the heist live on stage."
        ),
        "booked_seats": {
            "11:15 AM": ["C3", "C4", "D6"],
            "03:30 PM": ["E5", "E6", "F5", "F6"],
            "07:15 PM": ["B5", "B6", "C5", "C6", "D5", "D6"],
            "10:45 PM": ["E4", "E5"],
        },
    },
    {
        "movie_id": "mov_chronos_03",
        "title": "Samurai of the Neon Rain",
        "genre": "Action",
        "location": "Hyderabad",
        "theater_name": "Movie Magic Onyx 3D, Jubilee Hills",
        "showtimes": ["10:00 AM", "01:45 PM", "05:30 PM", "09:30 PM"],
        "price": 300,
        "duration": "2h 22m",
        "rating": "9.0",
        "certificate": "UA",
        "language": "English / Telugu",
        "format": "4DX Motion 3D",
        "accent_color": "#00f5d4",
        "secondary_color": "#ff5400",
        "tagline": "Steel meets hologram in the rain-washed skyline.",
        "description": (
            "In 2099 Neo-Kyoto, a lone cyber-ronin protects the last analog archive "
            "from an orbital syndicate in kinetic 4DX motion."
        ),
        "booked_seats": {
            "10:00 AM": ["D4", "D5"],
            "01:45 PM": ["C4", "C5", "C6", "E7"],
            "05:30 PM": ["B4", "B5", "D5", "D6", "F5"],
            "09:30 PM": ["E5", "E6", "F6"],
        },
    },
    {
        "movie_id": "mov_aurora_04",
        "title": "Song of the Starlight Whale",
        "genre": "Animation",
        "location": "Delhi",
        "theater_name": "Movie Magic Royale, Connaught Place",
        "showtimes": ["09:45 AM", "01:00 PM", "04:30 PM", "08:00 PM"],
        "price": 280,
        "duration": "1h 54m",
        "rating": "9.4",
        "certificate": "U",
        "language": "English / Hindi",
        "format": "RealD 3D",
        "accent_color": "#4cc9f0",
        "secondary_color": "#f72585",
        "tagline": "Some constellations swim beneath the clouds.",
        "description": (
            "A young cartographer and her clockwork fox sail across bioluminescent "
            "sky-oceans to reunite a cosmic leviathan with its pod."
        ),
        "booked_seats": {
            "09:45 AM": ["A3", "A4", "B3", "B4"],
            "01:00 PM": ["C5", "C6", "D5", "D6"],
            "04:30 PM": ["E3", "E4", "E5", "F4", "F5"],
            "08:00 PM": ["C4", "D4"],
        },
    },
    {
        "movie_id": "mov_monarch_05",
        "title": "Crown of Ember & Gold",
        "genre": "Fantasy",
        "location": "Mumbai",
        "theater_name": "Movie Magic Grand Pavilion, Bandra",
        "showtimes": ["11:00 AM", "03:00 PM", "07:00 PM", "10:30 PM"],
        "price": 380,
        "duration": "2h 46m",
        "rating": "8.8",
        "certificate": "UA",
        "language": "English",
        "format": "IMAX 2D Gold",
        "accent_color": "#ffbe0b",
        "secondary_color": "#fb5607",
        "tagline": "A kingdom forged in dragonfire never forgets its oath.",
        "description": (
            "Three exiled siblings reunite across shattered floating citadels to "
            "rekindle the sun-forge before winter swallows the realm."
        ),
        "booked_seats": {
            "11:00 AM": ["D5", "D6"],
            "03:00 PM": ["C4", "C5", "E5", "E6"],
            "07:00 PM": ["C5", "C6", "D5", "D6", "E4", "E5", "F5", "F6"],
            "10:30 PM": ["B5", "B6"],
        },
    },
    {
        "movie_id": "mov_symphony_06",
        "title": "Midnight Symphony in Vienna",
        "genre": "Drama",
        "location": "Chennai",
        "theater_name": "Movie Magic Heritage Hall, Nungambakkam",
        "showtimes": ["12:00 PM", "03:45 PM", "07:30 PM"],
        "price": 260,
        "duration": "2h 08m",
        "rating": "9.1",
        "certificate": "U",
        "language": "English / Tamil",
        "format": "Dolby Vision",
        "accent_color": "#e0aaff",
        "secondary_color": "#ffd166",
        "tagline": "One unfinished concerto. One unforgettable winter night.",
        "description": (
            "A prodigy cellist uncovers a lost 19th-century manuscript that intertwines "
            "two rival orchestras across generations."
        ),
        "booked_seats": {
            "12:00 PM": ["C4", "C5"],
            "03:45 PM": ["D4", "D5", "E5"],
            "07:30 PM": ["E4", "E5", "F4", "F5"],
        },
    },
    {
        "movie_id": "mov_quantum_07",
        "title": "Quantum Heist: Zero Hour",
        "genre": "Sci-Fi",
        "location": "New York",
        "theater_name": "Movie Magic Empire Flagship, Times Square",
        "showtimes": ["10:45 AM", "02:30 PM", "06:15 PM", "10:00 PM"],
        "price": 450,
        "duration": "2h 29m",
        "rating": "9.3",
        "certificate": "UA",
        "language": "English",
        "format": "IMAX 70mm",
        "accent_color": "#06d6a0",
        "secondary_color": "#118ab2",
        "tagline": "Steal the vault before the timeline collapses.",
        "description": (
            "An elite crew splits across two parallel seconds of time to disarm a "
            "gravitational core hidden beneath Manhattan."
        ),
        "booked_seats": {
            "10:45 AM": ["C5", "C6"],
            "02:30 PM": ["D4", "D5", "D6"],
            "06:15 PM": ["C4", "C5", "D5", "E5", "E6", "F5"],
            "10:00 PM": ["E4", "E5"],
        },
    },
    {
        "movie_id": "mov_crimson_08",
        "title": "Crimson Encore",
        "genre": "Thriller",
        "location": "London",
        "theater_name": "Movie Magic West End Velvet, Leicester Sq",
        "showtimes": ["11:30 AM", "04:00 PM", "08:15 PM"],
        "price": 420,
        "duration": "2h 11m",
        "rating": "8.7",
        "certificate": "UA",
        "language": "English",
        "format": "Dolby Atmos Luxe",
        "accent_color": "#ef233c",
        "secondary_color": "#ffd166",
        "tagline": "When the velvet curtains rise, nobody leaves unseen.",
        "description": (
            "During opening night at a historic London opera house, an encrypted "
            "projection reveals every secret in the royal box."
        ),
        "booked_seats": {
            "11:30 AM": ["B4", "B5"],
            "04:00 PM": ["C5", "D5", "E5"],
            "08:15 PM": ["D4", "D5", "E4", "E5", "F4"],
        },
    },
]

# ---------------------------------------------------------------------------
# DynamoDB Serialization Helpers
# ---------------------------------------------------------------------------
def to_dynamodb(obj):
    """Convert Python ints/floats recursively to Decimal for DynamoDB."""
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, int) and not isinstance(obj, bool):
        return Decimal(obj)
    if isinstance(obj, dict):
        return {k: to_dynamodb(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [to_dynamodb(v) for v in obj]
    return obj


def from_dynamodb(obj):
    """Convert DynamoDB Decimal values back to native Python int/float."""
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, dict):
        return {k: from_dynamodb(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [from_dynamodb(v) for v in obj]
    return obj


# ---------------------------------------------------------------------------
# AWS Boto3 Client Initialization + Local Preview Fallback
# ---------------------------------------------------------------------------
class LocalPreviewStore:
    """Thread-safe in-memory store used ONLY when AWS DynamoDB is unavailable locally."""

    def __init__(self):
        self._lock = threading.Lock()
        self.users = {}
        self.movies = {}
        self.bookings = {}
        for movie in SEED_MOVIES:
            self.movies[movie["movie_id"]] = _deep_copy_movie(movie)

    def get_user(self, email):
        with self._lock:
            u = self.users.get(email.lower())
            return dict(u) if u else None

    def put_user(self, user_item):
        with self._lock:
            self.users[user_item["email"].lower()] = dict(user_item)

    def list_movies(self):
        with self._lock:
            return [_deep_copy_movie(m) for m in self.movies.values()]

    def get_movie(self, movie_id):
        with self._lock:
            m = self.movies.get(movie_id)
            return _deep_copy_movie(m) if m else None

    def book_seats(self, movie_id, showtime, selected_seats, booking_record):
        with self._lock:
            movie = self.movies.get(movie_id)
            if not movie:
                return False, "Movie not found."
            booked_map = movie.setdefault("booked_seats", {})
            already_booked = set(booked_map.get(showtime, []))
            conflict = already_booked.intersection(selected_seats)
            if conflict:
                return False, f"Seats already booked: {', '.join(sorted(conflict))}"
            updated = sorted(already_booked.union(selected_seats))
            booked_map[showtime] = updated
            self.bookings[booking_record["booking_id"]] = dict(booking_record)
            return True, "Booked in local preview store."

    def get_booking(self, booking_id):
        with self._lock:
            b = self.bookings.get(booking_id)
            return dict(b) if b else None

    def list_user_bookings(self, email):
        with self._lock:
            results = [
                dict(b)
                for b in self.bookings.values()
                if b.get("user_email", "").lower() == email.lower()
            ]
            results.sort(key=lambda x: x.get("created_at", ""), reverse=True)
            return results


def _deep_copy_movie(movie):
    copy_m = dict(movie)
    copy_m["showtimes"] = list(movie.get("showtimes", []))
    copy_m["booked_seats"] = {
        k: list(v) for k, v in movie.get("booked_seats", {}).items()
    }
    return copy_m


class AWSBackend:
    """Encapsulates Amazon DynamoDB and Amazon SNS operations via Boto3 + IAM Role."""

    def __init__(self):
        self.region = AWS_REGION
        self.aws_connected = False
        self.aws_error = None
        self.dynamodb = None
        self.sns = None
        self.users_table = None
        self.movies_table = None
        self.bookings_table = None
        self.local_store = LocalPreviewStore()
        self._init_aws()

    def _init_aws(self):
        try:
            # Uses IAM Role on EC2 or default AWS CLI/env credentials automatically
            self.dynamodb = boto3.resource("dynamodb", region_name=self.region)
            self.sns = boto3.client("sns", region_name=self.region)

            self.users_table = self.dynamodb.Table(USERS_TABLE_NAME)
            self.movies_table = self.dynamodb.Table(MOVIES_TABLE_NAME)
            self.bookings_table = self.dynamodb.Table(BOOKINGS_TABLE_NAME)

            # Lightweight verification that credentials & tables exist
            self.movies_table.load()
            self.users_table.load()
            self.bookings_table.load()
            self.aws_connected = True
            logger.info("Connected to AWS DynamoDB tables in region %s.", self.region)
            self._seed_movies_if_empty()
        except (NoCredentialsError, ClientError, BotoCoreError, Exception) as exc:
            self.aws_connected = False
            self.aws_error = str(exc)
            if FORCE_AWS:
                logger.error("FORCE_AWS is enabled and AWS init failed: %s", exc)
                raise
            logger.warning(
                "AWS DynamoDB unavailable (%s). Running in Local Preview Mode.", exc
            )

    def _seed_movies_if_empty(self):
        if not self.aws_connected:
            return
        try:
            resp = self.movies_table.scan(Limit=1)
            if not resp.get("Items"):
                logger.info("Seeding %s with initial Movie Magic catalog...", MOVIES_TABLE_NAME)
                for movie in SEED_MOVIES:
                    self.movies_table.put_item(Item=to_dynamodb(movie))
        except (ClientError, BotoCoreError) as exc:
            logger.warning("Could not seed movies table: %s", exc)

    # ---- User Operations ----
    def get_user_by_email(self, email):
        email = email.strip().lower()
        if not self.aws_connected:
            return self.local_store.get_user(email)
        resp = self.users_table.get_item(Key={"email": email})
        item = resp.get("Item")
        return from_dynamodb(item) if item else None

    def create_user(self, user_item):
        user_item["email"] = user_item["email"].strip().lower()
        if not self.aws_connected:
            self.local_store.put_user(user_item)
            return True
        self.users_table.put_item(
            Item=to_dynamodb(user_item),
            ConditionExpression="attribute_not_exists(email)",
        )
        return True

    # ---- Movie Operations ----
    def list_movies(self, location="", genre="", query=""):
        if not self.aws_connected:
            movies = self.local_store.list_movies()
        else:
            resp = self.movies_table.scan()
            items = resp.get("Items", [])
            while "LastEvaluatedKey" in resp:
                resp = self.movies_table.scan(ExclusiveStartKey=resp["LastEvaluatedKey"])
                items.extend(resp.get("Items", []))
            movies = [from_dynamodb(m) for m in items]

        # Enrich with availability metadata & apply filters
        loc_filter = location.strip().lower()
        genre_filter = genre.strip().lower()
        q_filter = query.strip().lower()

        filtered = []
        total_seats = len(SEAT_ROWS) * SEATS_PER_ROW
        for m in movies:
            if loc_filter and loc_filter != "all" and m.get("location", "").lower() != loc_filter:
                continue
            if genre_filter and genre_filter != "all" and m.get("genre", "").lower() != genre_filter:
                continue
            if q_filter:
                haystack = " ".join([
                    m.get("title", ""),
                    m.get("genre", ""),
                    m.get("location", ""),
                    m.get("theater_name", ""),
                ]).lower()
                if q_filter not in haystack:
                    continue

            booked_map = m.get("booked_seats", {})
            showtimes = m.get("showtimes", [])
            avail_by_time = {}
            for st in showtimes:
                avail_by_time[st] = max(0, total_seats - len(booked_map.get(st, [])))
            m["availability_by_showtime"] = avail_by_time
            m["max_available_seats"] = max(avail_by_time.values()) if avail_by_time else total_seats
            filtered.append(m)

        filtered.sort(key=lambda x: float(x.get("rating", 0)), reverse=True)
        return filtered

    def get_movie(self, movie_id):
        if not self.aws_connected:
            return self.local_store.get_movie(movie_id)
        resp = self.movies_table.get_item(Key={"movie_id": movie_id})
        item = resp.get("Item")
        return from_dynamodb(item) if item else None

    # ---- Booking Operations ----
    def create_booking(self, movie_id, showtime, selected_seats, user):
        movie = self.get_movie(movie_id)
        if not movie:
            return False, "Movie not found.", None

        if showtime not in movie.get("showtimes", []):
            return False, "Invalid showtime selected.", None

        clean_seats = sorted({s.strip().upper() for s in selected_seats if s.strip()})
        if not clean_seats:
            return False, "Please select at least one seat.", None

        # Validate seat IDs & compute tiered pricing
        valid_seats = {f"{r}{c}" for r in SEAT_ROWS for c in range(1, SEATS_PER_ROW + 1)}
        base_price = float(movie.get("price", 300))
        total_amount = 0.0
        for seat in clean_seats:
            if seat not in valid_seats:
                return False, f"Invalid seat code: {seat}", None
            row_letter = seat[0]
            multiplier = ROW_TIERS.get(row_letter, {}).get("multiplier", 1.0)
            total_amount += round(base_price * multiplier, 2)

        booking_id = f"MM-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        now_iso = datetime.now(timezone.utc).isoformat()

        booking_record = {
            "booking_id": booking_id,
            "user_email": user["email"],
            "user_name": user["full_name"],
            "movie_id": movie_id,
            "movie_title": movie["title"],
            "theater_name": movie["theater_name"],
            "location": movie["location"],
            "format": movie.get("format", "Standard"),
            "showtime": showtime,
            "seats": clean_seats,
            "seat_count": len(clean_seats),
            "total_amount": round(total_amount, 2),
            "status": "CONFIRMED",
            "sns_notified": False,
            "sns_status_message": "",
            "created_at": now_iso,
        }

        if not self.aws_connected:
            ok, msg = self.local_store.book_seats(
                movie_id, showtime, clean_seats, booking_record
            )
            if not ok:
                return False, msg, None
            booking_record["sns_status_message"] = (
                "Local Preview Mode: SNS email skipped (configure SNS_TOPIC_ARN & AWS IAM on EC2)."
            )
            return True, "Booking confirmed (Local Preview Mode)!", booking_record

        # AWS DynamoDB update with conflict verification
        booked_map = movie.get("booked_seats", {})
        already_booked = set(booked_map.get(showtime, []))
        conflict = already_booked.intersection(clean_seats)
        if conflict:
            return False, f"Seats already booked: {', '.join(sorted(conflict))}", None

        updated_booked_list = sorted(already_booked.union(clean_seats))
        booked_map[showtime] = updated_booked_list

        try:
            self.movies_table.update_item(
                Key={"movie_id": movie_id},
                UpdateExpression="SET booked_seats = :bs",
                ExpressionAttributeValues={":bs": to_dynamodb(booked_map)},
            )

            # Publish booking confirmation via Amazon SNS
            sns_ok, sns_msg = self.send_booking_confirmation_email(booking_record)
            booking_record["sns_notified"] = sns_ok
            booking_record["sns_status_message"] = sns_msg

            self.bookings_table.put_item(Item=to_dynamodb(booking_record))
            return True, "Booking confirmed!", booking_record
        except (ClientError, BotoCoreError) as exc:
            logger.error("DynamoDB booking error: %s", exc)
            return False, f"Database error while booking: {exc}", None

    def get_booking(self, booking_id):
        if not self.aws_connected:
            return self.local_store.get_booking(booking_id)
        resp = self.bookings_table.get_item(Key={"booking_id": booking_id})
        item = resp.get("Item")
        return from_dynamodb(item) if item else None

    def list_user_bookings(self, email):
        if not self.aws_connected:
            return self.local_store.list_user_bookings(email)
        resp = self.bookings_table.scan(
            FilterExpression=Attr("user_email").eq(email.strip().lower())
        )
        items = [from_dynamodb(i) for i in resp.get("Items", [])]
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return items

    # ---- Amazon SNS Operations ----
    def send_booking_confirmation_email(self, booking):
        if not self.sns or not SNS_TOPIC_ARN:
            return False, "SNS_TOPIC_ARN is not configured; email alert skipped."

        subject = f"Movie Magic Ticket Confirmed: {booking['movie_title']} ({booking['booking_id']})"
        message = (
            f"Hello {booking['user_name']},\n\n"
            f"Your tickets with Movie Magic are CONFIRMED!\n"
            f"--------------------------------------------------\n"
            f"Booking ID   : {booking['booking_id']}\n"
            f"Movie        : {booking['movie_title']} ({booking['format']})\n"
            f"Theater      : {booking['theater_name']}, {booking['location']}\n"
            f"Showtime     : {booking['showtime']}\n"
            f"Seats        : {', '.join(booking['seats'])}\n"
            f"Total Paid   : INR {booking['total_amount']:.2f}\n"
            f"Booked By    : {booking['user_email']}\n"
            f"Timestamp    : {booking['created_at']}\n"
            f"--------------------------------------------------\n\n"
            f"Present your Booking ID at the cinema entrance.\n"
            f"Enjoy the show — Welcome to Movie Magic!"
        )
        try:
            resp = self.sns.publish(
                TopicArn=SNS_TOPIC_ARN,
                Subject=subject[:100],
                Message=message,
            )
            msg_id = resp.get("MessageId", "N/A")
            logger.info("SNS confirmation published (MessageId=%s)", msg_id)
            return True, f"Confirmation dispatched via Amazon SNS (Message ID: {msg_id})."
        except (ClientError, BotoCoreError) as exc:
            logger.error("Amazon SNS publish error: %s", exc)
            return False, f"SNS notification failed: {exc}"

    def subscribe_email_to_sns(self, email):
        if not self.aws_connected or not self.sns or not SNS_TOPIC_ARN:
            return False, "AWS SNS topic not configured."
        try:
            self.sns.subscribe(
                TopicArn=SNS_TOPIC_ARN,
                Protocol="email",
                Endpoint=email.strip().lower(),
            )
            return True, "Subscription email sent! Please check your inbox and confirm."
        except (ClientError, BotoCoreError) as exc:
            logger.warning("SNS subscribe failed for %s: %s", email, exc)
            return False, str(exc)


backend = AWSBackend()


# ---------------------------------------------------------------------------
# Template Context & Auth Decorator
# ---------------------------------------------------------------------------
@app.context_processor
def inject_global_context():
    return {
        "current_user": session.get("user"),
        "aws_connected": backend.aws_connected,
        "aws_region": backend.region,
        "sns_configured": bool(SNS_TOPIC_ARN),
    }


def login_required(view_fn):
    @wraps(view_fn)
    def wrapped(*args, **kwargs):
        if "user" not in session:
            flash("Please sign in to access your Movie Magic experience.", "warning")
            return redirect(url_for("login", next=request.path))
        return view_fn(*args, **kwargs)

    return wrapped


def _build_seat_grid(movie, showtime):
    booked = set(movie.get("booked_seats", {}).get(showtime, []))
    base_price = float(movie.get("price", 300))
    rows = []
    for row_letter in SEAT_ROWS:
        tier_info = ROW_TIERS[row_letter]
        seat_price = round(base_price * tier_info["multiplier"], 2)
        seats = []
        for num in range(1, SEATS_PER_ROW + 1):
            seat_id = f"{row_letter}{num}"
            seats.append({
                "id": seat_id,
                "row": row_letter,
                "number": num,
                "tier": tier_info["tier"],
                "price": seat_price,
                "booked": seat_id in booked,
            })
        rows.append({
            "row_letter": row_letter,
            "tier": tier_info["tier"],
            "price": seat_price,
            "seats": seats,
        })
    return rows


# ---------------------------------------------------------------------------
# Routes: 3D Intro, Auth & Post-Login 3D Celebration
# ---------------------------------------------------------------------------
@app.route("/")
def intro():
    """Grand 3D Theater Opening Intro presenting 'WELCOME TO CINEMA'."""
    return render_template("intro.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        phone = request.form.get("phone", "").strip()
        preferred_location = request.form.get("preferred_location", "Mumbai").strip()
        opt_in_sns = request.form.get("opt_in_sns") == "on"

        if not full_name or not email or len(password) < 6:
            flash("Please provide your name, a valid email, and a password (min 6 chars).", "danger")
            return render_template("register.html")

        if backend.get_user_by_email(email):
            flash("An account with this email already exists. Please log in.", "warning")
            return redirect(url_for("login"))

        user_record = {
            "email": email,
            "user_id": f"usr_{uuid.uuid4().hex[:10]}",
            "full_name": full_name,
            "password_hash": generate_password_hash(password),
            "phone": phone,
            "preferred_location": preferred_location,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        try:
            backend.create_user(user_record)
        except ClientError as exc:
            flash(f"Registration error: {exc}", "danger")
            return render_template("register.html")

        if (opt_in_sns or SNS_AUTO_SUBSCRIBE) and backend.aws_connected:
            ok, msg = backend.subscribe_email_to_sns(email)
            if ok:
                flash(msg, "info")

        session["user"] = {
            "email": user_record["email"],
            "user_id": user_record["user_id"],
            "full_name": user_record["full_name"],
            "preferred_location": user_record["preferred_location"],
        }
        flash("Account created! Entering Movie Magic...", "success")
        return redirect(url_for("welcome"))

    locations = sorted({m["location"] for m in SEED_MOVIES})
    return render_template("register.html", locations=locations)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = backend.get_user_by_email(email)
        if not user or not check_password_hash(user.get("password_hash", ""), password):
            flash("Invalid email or password. Please try again.", "danger")
            return render_template("login.html")

        session["user"] = {
            "email": user["email"],
            "user_id": user.get("user_id", ""),
            "full_name": user.get("full_name", "Cinema Guest"),
            "preferred_location": user.get("preferred_location", "Mumbai"),
        }
        session["just_logged_in"] = True
        return redirect(url_for("welcome"))

    return render_template("login.html")


@app.route("/welcome")
@login_required
def welcome():
    """Post-login 3D Animated Celebration presenting 'WELCOME TO MOVIE MAGIC'."""
    next_url = request.args.get("next") or url_for("movies")
    return render_template("welcome.html", next_url=next_url)


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been signed out. See you at the next premiere!", "info")
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Routes: Movie Search, Seat Map & Booking Flow
# ---------------------------------------------------------------------------
@app.route("/movies")
def movies():
    location = request.args.get("location", "all")
    genre = request.args.get("genre", "all")
    query = request.args.get("q", "")

    all_movies = backend.list_movies()
    locations = sorted({m["location"] for m in all_movies})
    genres = sorted({m["genre"] for m in all_movies})
    filtered_movies = backend.list_movies(location=location, genre=genre, query=query)

    return render_template(
        "movies.html",
        movies=filtered_movies,
        locations=locations,
        genres=genres,
        selected_location=location,
        selected_genre=genre,
        search_query=query,
    )


@app.route("/book/<movie_id>")
@login_required
def book_movie(movie_id):
    movie = backend.get_movie(movie_id)
    if not movie:
        flash("Movie not found.", "danger")
        return redirect(url_for("movies"))

    showtimes = movie.get("showtimes", [])
    selected_showtime = request.args.get("showtime")
    if not selected_showtime or selected_showtime not in showtimes:
        selected_showtime = showtimes[0] if showtimes else "07:00 PM"

    seat_rows = _build_seat_grid(movie, selected_showtime)
    return render_template(
        "book.html",
        movie=movie,
        showtimes=showtimes,
        selected_showtime=selected_showtime,
        seat_rows=seat_rows,
        row_tiers=ROW_TIERS,
    )


@app.route("/booking-confirmation/<booking_id>")
@login_required
def booking_confirmation(booking_id):
    booking = backend.get_booking(booking_id)
    if not booking:
        flash("Booking record not found.", "danger")
        return redirect(url_for("my_bookings"))
    return render_template("confirmation.html", booking=booking)


@app.route("/my-bookings")
@login_required
def my_bookings():
    user_email = session["user"]["email"]
    bookings = backend.list_user_bookings(user_email)
    return render_template("bookings.html", bookings=bookings)


# ---------------------------------------------------------------------------
# JSON API Endpoints
# ---------------------------------------------------------------------------
@app.route("/api/movies")
def api_movies():
    location = request.args.get("location", "all")
    genre = request.args.get("genre", "all")
    query = request.args.get("q", "")
    return jsonify({"movies": backend.list_movies(location=location, genre=genre, query=query)})


@app.route("/api/seats/<movie_id>")
def api_seats(movie_id):
    movie = backend.get_movie(movie_id)
    if not movie:
        return jsonify({"error": "Movie not found"}), 404
    showtime = request.args.get("showtime") or movie["showtimes"][0]
    return jsonify({
        "movie_id": movie_id,
        "showtime": showtime,
        "seat_rows": _build_seat_grid(movie, showtime),
    })


@app.route("/api/book", methods=["POST"])
@login_required
def api_book():
    payload = request.get_json(silent=True) or {}
    movie_id = payload.get("movie_id", "")
    showtime = payload.get("showtime", "")
    seats = payload.get("seats", [])

    ok, message, booking = backend.create_booking(
        movie_id=movie_id,
        showtime=showtime,
        selected_seats=seats,
        user=session["user"],
    )
    if not ok:
        return jsonify({"success": False, "message": message}), 400

    return jsonify({
        "success": True,
        "message": message,
        "booking": booking,
        "redirect_url": url_for("booking_confirmation", booking_id=booking["booking_id"]),
    })


@app.route("/api/subscribe-sns", methods=["POST"])
@login_required
def api_subscribe_sns():
    email = session["user"]["email"]
    ok, msg = backend.subscribe_email_to_sns(email)
    return jsonify({"success": ok, "message": msg}), (200 if ok else 400)


@app.route("/health")
def health():
    """Health check endpoint for EC2 / Nginx / AWS Target Groups."""
    return jsonify({
        "status": "healthy",
        "service": "movie-magic",
        "aws_connected": backend.aws_connected,
        "aws_region": backend.region,
        "sns_configured": bool(SNS_TOPIC_ARN),
        "tables": {
            "users": USERS_TABLE_NAME,
            "movies": MOVIES_TABLE_NAME,
            "bookings": BOOKINGS_TABLE_NAME,
        },
        "mode": "aws-cloud" if backend.aws_connected else "local-preview",
    })


# ---------------------------------------------------------------------------
# Development Entry Point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "true").lower() == "true"
    app.run(host=host, port=port, debug=debug)
