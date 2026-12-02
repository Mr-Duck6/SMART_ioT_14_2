
import os
import json
import time
import math
import random
import sqlite3
import logging
from datetime import datetime, timedelta

import numpy as np
import paho.mqtt.client as mqtt
import joblib

from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score


MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))

DATA_DIR = os.getenv("DATA_DIR", "data")
MODEL_DIR = os.getenv("MODEL_DIR", "models")

DB_PATH = os.path.join(DATA_DIR, "occupancy.db")
MODEL_PATH = os.path.join(MODEL_DIR, "occupancy_model.joblib")

ROOMS = {
    "living_room": 0,
    "bedroom": 1,
    "office": 2,
}

HISTORY_DAYS = 90
SIMULATION_INTERVAL = 30

FEATURES = [
    "room_code",
    "hour",
    "weekday",
    "is_weekend",
    "special_event",
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

logger = logging.getLogger("EdgeAI")

random.seed(42)
np.random.seed(42)


def get_connection():
    return sqlite3.connect(DB_PATH)


def initialize_database():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(MODEL_DIR, exist_ok=True)

    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS occupancy_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                occupancy INTEGER NOT NULL,
                temperature REAL,
                illuminance REAL,
                special_event INTEGER
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS prediction_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                target_time TEXT NOT NULL,
                probability REAL NOT NULL,
                predicted_occupancy INTEGER NOT NULL,
                uncertainty REAL NOT NULL
            )
        """)

    logger.info("SQLite database initialized: %s", DB_PATH)


def is_special_event(moment):
    """
    Simulated special events:
    5th and 19th day of each month, from 17:00 to 22:00.
    """
    return int(moment.day in (5, 19) and 17 <= moment.hour <= 22)


def occupancy_probability(room, moment):
    """
    Synthetic occupancy patterns for each room.
    Returns probability between 0 and 1.
    """

    hour = moment.hour
    weekday = moment.weekday()
    weekend = weekday >= 5

    probability = 0.05

    if room == "living_room":
        if 7 <= hour < 10:
            probability = 0.55
        elif 12 <= hour < 15:
            probability = 0.45
        elif 18 <= hour < 23:
            probability = 0.85
        elif weekend and 10 <= hour < 18:
            probability = 0.65

    elif room == "bedroom":
        if hour >= 22 or hour < 7:
            probability = 0.90
        elif 7 <= hour < 9:
            probability = 0.35
        elif weekend and 9 <= hour < 11:
            probability = 0.50

    elif room == "office":
        if not weekend and 8 <= hour < 18:
            probability = 0.85
        elif not weekend and 18 <= hour < 20:
            probability = 0.25
        elif weekend and 10 <= hour < 13:
            probability = 0.15

    if is_special_event(moment):
        if room == "living_room":
            probability = max(probability, 0.95)
        elif room == "bedroom":
            probability *= 0.65

    return min(max(probability, 0.01), 0.99)


def generate_occupancy(room, moment):
    probability = occupancy_probability(room, moment)
    return int(random.random() < probability)


def generate_historical_data():
    """
    Generate 90 days of simulated occupancy history.
    Data is generated every 30 minutes for all rooms.
    """

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT COUNT(*) FROM occupancy_history"
        ).fetchone()[0]

        if existing > 0:
            logger.info(
                "Historical data already exists: %s records",
                existing,
            )
            return

        logger.info("Generating %s days of historical data...", HISTORY_DAYS)

        now = datetime.now().replace(second=0, microsecond=0)
        start = now - timedelta(days=HISTORY_DAYS)

        records = []

        moment = start

        while moment <= now:
            for room in ROOMS:
                occupancy = generate_occupancy(room, moment)

                daylight = max(
                    0,
                    math.sin(math.pi * (moment.hour - 6) / 12),
                )

                illuminance = round(
                    daylight * 500 + random.uniform(0, 30),
                    1,
                )

                temperature = round(
                    21.0
                    + occupancy * 0.5
                    + math.sin(moment.hour / 24 * 2 * math.pi)
                    + random.uniform(-0.5, 0.5),
                    1,
                )

                records.append((
                    room,
                    moment.isoformat(),
                    occupancy,
                    temperature,
                    illuminance,
                    is_special_event(moment),
                ))

            moment += timedelta(minutes=30)

        conn.executemany("""
            INSERT INTO occupancy_history (
                room, timestamp, occupancy,
                temperature, illuminance, special_event
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, records)

    logger.info("Generated %s historical records.", len(records))


def extract_features(room, moment):
    return [
        ROOMS[room],
        moment.hour,
        moment.weekday(),
        int(moment.weekday() >= 5),
        is_special_event(moment),
    ]


def train_model():
    logger.info("Loading historical data for model training...")

    with get_connection() as conn:
        rows = conn.execute("""
            SELECT room, timestamp, occupancy
            FROM occupancy_history
        """).fetchall()

    if len(rows) < 100:
        raise RuntimeError("Not enough historical data for training.")

    X = []
    y = []

    for room, timestamp, occupancy in rows:
        moment = datetime.fromisoformat(timestamp)
        X.append(extract_features(room, moment))
        y.append(occupancy)

    X = np.array(X)
    y = np.array(y)

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=0.20,
        random_state=42,
        stratify=y,
    )

    model = RandomForestClassifier(
        n_estimators=150,
        max_depth=12,
        min_samples_leaf=2,
        class_weight="balanced",
        random_state=42,
        n_jobs=-1,
    )

    logger.info("Training Random Forest model...")

    model.fit(X_train, y_train)

    predictions = model.predict(X_test)

    metrics = {
        "accuracy": round(float(accuracy_score(y_test, predictions)), 4),
        "precision": round(
            float(precision_score(y_test, predictions, zero_division=0)), 4
        ),
        "recall": round(
            float(recall_score(y_test, predictions, zero_division=0)), 4
        ),
        "f1_score": round(
            float(f1_score(y_test, predictions, zero_division=0)), 4
        ),
        "training_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
    }

    joblib.dump(model, MODEL_PATH)

    logger.info("Model saved: %s", MODEL_PATH)
    logger.info("Model metrics: %s", metrics)

    return model, metrics



def predict_occupancy(model, room, target_time):
    features = np.array([extract_features(room, target_time)])

    probability = float(model.predict_proba(features)[0][1])

    tree_probabilities = []

    for tree in model.estimators_:
        tree_probability = tree.predict_proba(features)[0]
        positive_class_index = list(tree.classes_).index(1)
        tree_probabilities.append(tree_probability[positive_class_index])

    uncertainty = float(np.std(tree_probabilities))

    predicted_occupancy = int(probability >= 0.5)

    return {
        "predicted_occupancy": predicted_occupancy,
        "probability": round(probability, 4),
        "uncertainty": round(uncertainty, 4),
        "target_time": target_time.isoformat(),
    }



def generate_sensor_data(room, moment):
    occupancy = generate_occupancy(room, moment)

    daylight = max(
        0,
        math.sin(math.pi * (moment.hour - 6) / 12),
    )

    illuminance = round(
        daylight * 500 + random.uniform(0, 30),
        1,
    )

    temperature = round(
        21.0
        + occupancy * 0.5
        + math.sin(moment.hour / 24 * 2 * math.pi)
        + random.uniform(-0.5, 0.5),
        1,
    )

    return {
        "room": room,
        "occupancy": occupancy,
        "temperature": temperature,
        "illuminance": illuminance,
        "special_event": is_special_event(moment),
        "timestamp": moment.isoformat(),
    }


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        logger.info("Connected to MQTT broker: %s:%s", MQTT_HOST, MQTT_PORT)
    else:
        logger.error("MQTT connection failed: %s", reason_code)


def publish_json(client, topic, payload):
    message = json.dumps(payload)

    result = client.publish(
        topic,
        message,
        qos=1,
        retain=True,
    )

    if result.rc != mqtt.MQTT_ERR_SUCCESS:
        logger.warning("Could not publish to topic %s", topic)


def save_prediction(room, prediction):
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO prediction_log (
                room, timestamp, target_time,
                probability, predicted_occupancy, uncertainty
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            room,
            datetime.now().isoformat(),
            prediction["target_time"],
            prediction["probability"],
            prediction["predicted_occupancy"],
            prediction["uncertainty"],
        ))


def main():
    initialize_database()
    generate_historical_data()

    model, metrics = train_model()

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="occupancy-edge-ai",
    )

    client.on_connect = on_connect

    logger.info("Connecting to MQTT broker...")

    while True:
        try:
            client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
            break
        except Exception as error:
            logger.error("MQTT unavailable: %s. Retrying in 5 seconds.", error)
            time.sleep(5)

    client.loop_start()

    for _ in range(20):
        if client.is_connected():
            break
        time.sleep(0.5)

    publish_json(client, "home/ml/accuracy", {
        **metrics,
        "model": "RandomForestClassifier",
        "timestamp": datetime.now().isoformat(),
    })

    logger.info("Edge AI service started successfully.")

    while True:
        try:
            now = datetime.now()
            target_time = now + timedelta(hours=1)

            for room in ROOMS:
                sensor_data = generate_sensor_data(room, now)

                publish_json(
                    client,
                    f"home/{room}/telemetry",
                    sensor_data,
                )

                prediction = predict_occupancy(
                    model,
                    room,
                    target_time,
                )

                prediction_message = {
                    "room": room,
                    **prediction,
                    "model": "RandomForestClassifier",
                    "timestamp": now.isoformat(),
                }

                publish_json(
                    client,
                    f"home/{room}/prediction",
                    prediction_message,
                )

                save_prediction(room, prediction)

                logger.info(
                    "%s | occupancy=%s | probability=%.2f | uncertainty=%.3f",
                    room,
                    prediction["predicted_occupancy"],
                    prediction["probability"],
                    prediction["uncertainty"],
                )

            time.sleep(SIMULATION_INTERVAL)

        except KeyboardInterrupt:
            logger.info("Stopping Edge AI service...")
            break

        except Exception:
            logger.exception("Error in Edge AI loop")
            time.sleep(5)

    client.loop_stop()
    client.disconnect()


if __name__ == "__main__":
    main()
