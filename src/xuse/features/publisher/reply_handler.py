import logging
import time
import random
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, ElementClickInterceptedException, StaleElementReferenceException

from xuse.core.browser_manager import BrowserManager
from xuse.features.scraper.parsing import find_article_with_status_id
from xuse.models import ScrapedTweet

logger = logging.getLogger(__name__)

REPLY_ERROR_TOAST_XPATH = (
    "//div[@data-testid='toast'][contains(., 'Try again') or contains(., 'rate limit') "
    "or contains(., 'over the limit') or contains(., 'went wrong')]"
)
REPLY_ANY_TOAST_XPATH = "//div[@data-testid='toast']"

_SENT_TOAST_TEXTS = {"your post was sent", "your reply was sent", "your tweet was sent"}


def _toast_key(element):
    return getattr(element, 'id', None) or id(element)


def _snapshot_toasts(driver):
    """Capture node identities so an old success notification is not reused."""
    return {_toast_key(el) for el in driver.find_elements(By.XPATH, REPLY_ANY_TOAST_XPATH)}


def _new_sent_toast(driver, before_toasts):
    for element in driver.find_elements(By.XPATH, REPLY_ANY_TOAST_XPATH):
        try:
            if _toast_key(element) in before_toasts or not element.is_displayed():
                continue
            text = ' '.join((element.text or '').casefold().split())
            if any(text in {sent, sent + '.', sent + ' view', sent + '. view'} for sent in _SENT_TOAST_TEXTS):
                return element
        except StaleElementReferenceException:
            continue
    return False


def _find_error_toast(driver, timeout: float = 3.0):
    """Return the platform error toast element if one appears, else None."""
    try:
        return WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located((By.XPATH, REPLY_ERROR_TOAST_XPATH))
        )
    except Exception:
        return None


def _confirm_reply_submission(driver, dialog, textarea, timeout: float = 10.0, *, before_toasts=()) -> bool:
    """Require a fresh explicit success toast; DOM detachment is not proof.

    Re-rendering, closing a draft, or navigating away all detach an editor
    without publishing it. Keep the editor arguments for caller compatibility.
    """
    try:
        WebDriverWait(driver, timeout).until(lambda d: _new_sent_toast(d, before_toasts))
        return True
    except Exception:
        return False


def reply_to_tweet(browser_manager: BrowserManager, original_tweet: ScrapedTweet, reply_text: str) -> bool:
    driver = browser_manager.get_driver()
    time.sleep(random.uniform(0.8, 2.2))
    if not original_tweet.tweet_url:
        logger.error(f"Cannot reply to tweet {original_tweet.tweet_id}: Missing tweet URL.")
        return False
    if not reply_text:
        logger.error(f"Cannot reply to tweet {original_tweet.tweet_id}: Reply text is empty.")
        return False

    logger.info(
        f"Attempting to reply to tweet {original_tweet.tweet_id} with text: '{reply_text[:50]}...'"
    )

    try:
        if not browser_manager.navigate_to(str(original_tweet.tweet_url)):
            logger.error("Reply target navigation failed; no reply submitted.")
            return False
        time.sleep(3)

        main_tweet_element = WebDriverWait(driver, 15).until(
            lambda d: find_article_with_status_id(d, str(original_tweet.tweet_id))
        )

        reply_icon_button = WebDriverWait(main_tweet_element, 10).until(
            EC.element_to_be_clickable((By.XPATH, ".//button[@data-testid='reply']"))
        )
        reply_icon_button.click()
        logger.info(f"Clicked reply icon for tweet {original_tweet.tweet_id}.")
        time.sleep(2)

        dialog = None
        try:
            dialog = WebDriverWait(driver, 12).until(
                EC.presence_of_element_located((By.XPATH, "//div[@role='dialog' and @aria-modal='true']"))
            )
        except TimeoutException:
            dialog = None

        reply_text_area = None
        candidates = []
        if dialog is not None:
            candidates.append((dialog, ".//div[@data-testid='tweetTextarea_0' and @role='textbox']"))
        candidates.append((driver, "//div[@data-testid='tweetTextarea_0' and @role='textbox']"))
        candidates.append((driver, "//div[@data-testid='tweetTextarea_0']"))

        last_error = None
        for scope, xpath in candidates:
            try:
                reply_text_area = WebDriverWait(scope, 18).until(
                    EC.presence_of_element_located((By.XPATH, xpath))
                )
                break
            except Exception as e:
                last_error = e
                continue
        if not reply_text_area:
            raise TimeoutException(f"Reply textarea not found. Last error: {last_error}")
        try:
            reply_text_area.click()
            reply_text_area.send_keys(Keys.CONTROL, "a")
            reply_text_area.send_keys(Keys.BACKSPACE)
        except Exception:
            pass
        safe_reply = (reply_text or "")[:270]
        reply_text_area.send_keys(safe_reply)
        logger.info("Typed reply text into textarea.")

        try:
            WebDriverWait(driver, 5).until(
                EC.invisibility_of_element_located((By.CSS_SELECTOR, "[data-testid='twc-cc-mask']"))
            )
        except Exception:
            pass

        def find_enabled_reply_button():
            try:
                scope = dialog if dialog is not None else driver
                btn = scope.find_element(
                    By.XPATH,
                    ".//button[@data-testid='tweetButton' and not(@disabled) and not(@aria-disabled='true')]",
                )
                return btn
            except Exception:
                return None

        reply_post_button = None
        for attempt in range(3):
            reply_post_button = find_enabled_reply_button()
            if reply_post_button:
                break
            try:
                reply_text_area.send_keys(" ")
                reply_text_area.send_keys(Keys.BACKSPACE)
            except Exception:
                pass
            time.sleep(0.5)

        if not reply_post_button:
            logger.warning("Reply button still disabled; attempting Ctrl+Enter fallback.")
            before_toasts = _snapshot_toasts(driver)
            try:
                reply_text_area.send_keys(Keys.CONTROL, Keys.ENTER)
            except Exception as e:
                logger.error(f"Failed to submit reply via Ctrl+Enter fallback: {e}")
                return False

            error_toast = _find_error_toast(driver)
            if error_toast is not None:
                logger.error(
                    "Reply failed — platform error or limit detected after keyboard fallback: %s",
                    (error_toast.text or "").strip(),
                )
                return False

            if not _confirm_reply_submission(driver, dialog, reply_text_area, before_toasts=before_toasts):
                logger.error(
                    f"Ctrl+Enter fallback produced no submission confirmation for tweet "
                    f"{original_tweet.tweet_id}; treating the reply as failed."
                )
                return False
            return True

        before_toasts = _snapshot_toasts(driver)
        try:
            try:
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", reply_post_button)
            except Exception:
                pass
            reply_post_button.click()
        except ElementClickInterceptedException:
            logger.warning("Reply button click intercepted, trying JS click.")
            try:
                driver.execute_script("arguments[0].click();", reply_post_button)
            except Exception:
                logger.warning("JS click failed; sending Ctrl+Enter as fallback for reply.")
                try:
                    reply_text_area.send_keys(Keys.CONTROL, Keys.ENTER)
                except Exception as e:
                    logger.error(f"Failed to submit reply via keyboard fallback: {e}")
                    return False

        logger.info("Clicked 'Reply' button in composer.")

        error_toast = _find_error_toast(driver)
        if error_toast is not None:
            logger.error(
                "Reply failed — platform error or limit detected: %s",
                (error_toast.text or "").strip(),
            )
            return False

        if not _confirm_reply_submission(driver, dialog, reply_text_area, before_toasts=before_toasts):
            logger.error(
                f"No submission confirmation for reply to tweet {original_tweet.tweet_id}; "
                "treating the reply as failed."
            )
            return False

        time.sleep(random.uniform(1.2, 2.6))
        return True
    except TimeoutException as e:
        logger.error(
            f"Timeout while trying to reply to tweet {original_tweet.tweet_id}: {e}"
        )
        return False
    except Exception as e:
        logger.error(
            f"Failed to reply to tweet {original_tweet.tweet_id}: {e}", exc_info=True
        )
        return False
