import time
import random


def call_with_retry(fn, max_retries=3, base_delay=1.0):
    """
    Call fn() with retry + exponential backoff.
    Retries up to max_retries times on ANY exception.
    Returns (result, None) on success, or (None, error) if all retries fail.

    Backoff: 1s, 2s, 4s (doubling), plus a little random jitter so that
    if multiple batches fail at once, they don't all retry at the exact
    same moment and hammer the API simultaneously.
    """
    last_error = None

    for attempt in range(1, max_retries + 1):
        try:
            result = fn()
            return result, None
        except Exception as e:
            last_error = e
            print(f"Attempt {attempt}/{max_retries} failed: {e}")
            if attempt < max_retries:
                delay = base_delay * (2 ** (attempt - 1)) + random.uniform(0, 0.5)
                print(f"Retrying in {delay:.1f}s...")
                time.sleep(delay)

    return None, last_error