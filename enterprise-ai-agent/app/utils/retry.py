from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
import httpx
import openai


def openai_retry(func):
    return retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(min=1, max=10),
        retry=retry_if_exception_type((openai.RateLimitError, openai.APIConnectionError)),
    )(func)


def http_retry(func):
    return retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(min=1, max=8),
        retry=retry_if_exception_type((httpx.HTTPError, ConnectionError)),
    )(func)
