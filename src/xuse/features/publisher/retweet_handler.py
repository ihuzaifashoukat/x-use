import logging
import time
import random
from typing import Optional

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException

from xuse.core.browser_manager import BrowserManager
from xuse.features.scraper.parsing import find_article_with_status_id
from xuse.models import ScrapedTweet

from .reply_handler import _find_error_toast, _snapshot_toasts, _new_sent_toast

logger = logging.getLogger(__name__)


def _confirm_quote_submission(driver, quote_text_area, timeout: float = 10.0, *, before_toasts=()) -> bool:
    """A quote needs an explicit fresh success toast, not editor detachment."""
    try:
        WebDriverWait(driver, timeout).until(lambda d: _new_sent_toast(d, before_toasts))
        return True
    except Exception:
        return False


def retweet_or_quote(
    browser_manager: BrowserManager,
    original_tweet: ScrapedTweet,
    final_quote_text: Optional[str],
) -> bool:
    driver = browser_manager.get_driver()
    if not original_tweet.tweet_url:
        logger.error(f"Cannot retweet tweet {original_tweet.tweet_id}: Missing tweet URL.")
        return False

    is_quote_tweet = bool(final_quote_text)
    action_type_log = "Quote Tweet" if is_quote_tweet else "Retweet"
    logger.info(f"Attempting {action_type_log} for tweet ID: {original_tweet.tweet_id}")
    if final_quote_text:
        logger.info(f"Quote text: '{final_quote_text[:50]}...'")

    try:
        if not browser_manager.navigate_to(str(original_tweet.tweet_url)):
            logger.error("Repost target navigation failed; no action submitted.")
            return False
        time.sleep(random.uniform(2.0, 3.8))

        main_tweet_element = WebDriverWait(driver, 15).until(
            lambda d: find_article_with_status_id(d, str(original_tweet.tweet_id))
        )

        try:
            already_reposted_btn = WebDriverWait(main_tweet_element, 3).until(
                EC.presence_of_element_located((By.XPATH, ".//button[@data-testid='unretweet']"))
            )
            if already_reposted_btn:
                if is_quote_tweet:
                    logger.error(
                        f"Tweet {original_tweet.tweet_id} is already reposted; the requested "
                        "quote was not posted. Reporting failure instead of a fabricated success."
                    )
                    return False
                logger.info(f"Tweet {original_tweet.tweet_id} already reposted. Skipping confirm.")
                return True
        except TimeoutException:
            pass

        try:
            retweet_icon_button = WebDriverWait(main_tweet_element, 8).until(
                EC.element_to_be_clickable((By.XPATH, ".//button[@data-testid='retweet']"))
            )
        except TimeoutException:
            retweet_icon_button = WebDriverWait(main_tweet_element, 8).until(
                EC.presence_of_element_located((By.XPATH, ".//button[@data-testid='retweet']"))
            )
        try:
            try:
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", retweet_icon_button)
            except Exception:
                pass
            retweet_icon_button.click()
        except Exception:
            try:
                driver.execute_script("arguments[0].click();", retweet_icon_button)
            except Exception:
                pass
        logger.info(f"Clicked retweet icon for tweet {original_tweet.tweet_id}.")
        time.sleep(0.6)

        if is_quote_tweet:
            try:
                quote_option = WebDriverWait(driver, 5).until(
                    EC.element_to_be_clickable((By.XPATH, "//div[@role='menuitem' and contains(., 'Quote')]"))
                )
            except TimeoutException:
                quote_option = WebDriverWait(driver, 5).until(
                    EC.element_to_be_clickable((By.XPATH, "//div[@data-testid='Dropdown']//a[contains(@href,'/compose/tweet')]"))
                )
            quote_option.click()
            logger.info("Clicked 'Quote' option.")
            time.sleep(2)

            quote_text_area_xpath = "//div[@data-testid='tweetTextarea_0' and @role='textbox']"
            quote_text_area = WebDriverWait(driver, 15).until(
                EC.presence_of_element_located((By.XPATH, quote_text_area_xpath))
            )
            try:
                quote_text_area.click()
                from selenium.webdriver.common.keys import Keys
                quote_text_area.send_keys(Keys.CONTROL, "a")
                quote_text_area.send_keys(Keys.BACKSPACE)
            except Exception:
                pass
            safe_quote = (final_quote_text or "")[:270]
            quote_text_area.send_keys(safe_quote)
            logger.info("Typed quote text.")

            post_button = WebDriverWait(driver, 12).until(
                EC.element_to_be_clickable((By.XPATH, "//button[@data-testid='tweetButton']"))
            )
            before_toasts = _snapshot_toasts(driver)
            post_button.click()
            logger.info("Clicked 'Post' for quote tweet.")

            error_toast = _find_error_toast(driver)
            if error_toast is not None:
                logger.error(
                    "Quote tweet failed — platform error or limit detected: %s",
                    (error_toast.text or "").strip(),
                )
                return False
            if not _confirm_quote_submission(driver, quote_text_area, before_toasts=before_toasts):
                logger.error(
                    f"No submission confirmation for quote of tweet {original_tweet.tweet_id}; "
                    "treating the quote as failed."
                )
                return False
        else:
            confirm_retweet_button = None
            last_error = None
            for attempt in range(3):
                dropdown = None
                try:
                    dropdown = WebDriverWait(driver, 6).until(
                        EC.presence_of_element_located((By.XPATH, "//div[@data-testid='Dropdown' or @role='menu']"))
                    )
                except TimeoutException as e:
                    last_error = e
                if dropdown is not None and confirm_retweet_button is None:
                    try:
                        confirm_retweet_button = WebDriverWait(dropdown, 4).until(
                            EC.element_to_be_clickable((By.XPATH, ".//*[@data-testid='retweetConfirm']"))
                        )
                    except TimeoutException as e:
                        last_error = e
                if confirm_retweet_button is None:
                    try:
                        confirm_retweet_button = WebDriverWait(driver, 4).until(
                            EC.element_to_be_clickable((By.XPATH, "//div[@role='menu']//div[contains(., 'Repost')] | //div[@data-testid='Dropdown']//div[contains(., 'Repost')] | //div[@role='menu']//div[contains(., 'Retweet')]"))
                        )
                    except TimeoutException as e:
                        last_error = e
                if confirm_retweet_button:
                    break
                try:
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", retweet_icon_button)
                except Exception:
                    pass
                try:
                    retweet_icon_button.click()
                except Exception:
                    try:
                        driver.execute_script("arguments[0].click();", retweet_icon_button)
                    except Exception:
                        pass
                time.sleep(0.8)

            if not confirm_retweet_button:
                try:
                    WebDriverWait(main_tweet_element, 3).until(
                        EC.presence_of_element_located((By.XPATH, ".//button[@data-testid='unretweet']"))
                    )
                    logger.info(f"Repost appears active for tweet {original_tweet.tweet_id} (unretweet visible).")
                    return True
                except TimeoutException:
                    raise TimeoutException(f"Retweet confirm not found. Last error: {last_error}")

            try:
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", confirm_retweet_button)
            except Exception:
                pass
            try:
                confirm_retweet_button.click()
            except Exception:
                driver.execute_script("arguments[0].click();", confirm_retweet_button)
            logger.info("Clicked 'Repost' (confirm retweet) option.")

            try:
                WebDriverWait(main_tweet_element, 8).until(
                    EC.presence_of_element_located((By.XPATH, ".//button[@data-testid='unretweet']"))
                )
            except TimeoutException:
                logger.error(
                    f"Repost of tweet {original_tweet.tweet_id} was not confirmed "
                    "(button never flipped to 'unretweet')."
                )
                return False

        time.sleep(random.uniform(2.0, 4.5))
        logger.info(f"{action_type_log} for tweet {original_tweet.tweet_id} successful.")
        return True
    except TimeoutException as e:
        logger.error(f"Timeout during {action_type_log.lower()} for tweet {original_tweet.tweet_id}: {e}")
        return False
    except Exception as e:
        logger.error(f"Failed to {action_type_log.lower()} tweet {original_tweet.tweet_id}: {e}", exc_info=True)
        return False
