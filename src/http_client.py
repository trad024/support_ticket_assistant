"""One shared async HTTP client per process + a retry policy for OUR direct calls (Ollama embeddings, health).

LLM SDKs (Groq) retry on their own: never wrap them with this, or attempts multiply.
Never use it on non-idempotent calls (refunds, approvals): a retried POST there is a duplicate refund.
"""
import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

RETRY_STATUS = {429, 502, 503, 504} #429 Too Many Requests
                                    #502 Bad Gateway
                                    #503 Service Unavailable
                                    #504 Gateway Timeout

                            
def make_http_client(timeout_s: float = 30.0) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_s),
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
    )


def _transient(e: BaseException) -> bool:
    if isinstance(e, httpx.HTTPStatusError):
        return e.response.status_code in RETRY_STATUS
    return isinstance(e, httpx.TransportError)  # connection refused/reset, timeouts


# ponytail: ignores Retry-After headers; Ollama/MLflow don't send them. Add wait_retry_after if a provider does.
retry_transient = retry(
    retry=retry_if_exception(_transient),
    wait=wait_exponential(multiplier=0.5, max=8),
    stop=stop_after_attempt(3),
    reraise=True,
)
