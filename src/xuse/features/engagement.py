import os
import logging
import sys
import time
from typing import Optional
from selenium.webdriver.remote.webelement import WebElement

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, ElementClickInterceptedException

try:
    from ..core.browser_manager import BrowserManager
    from ..core.config_loader import ConfigLoader
    from ..utils.logger import setup_logger
    from ..data_models import ScrapedTweet, AccountConfig
    from .scraper.parsing import find_article_with_status_id, extract_status_id
except ImportError:
    sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
    from xuse.core.browser_manager import BrowserManager
    from xuse.core.config_loader import ConfigLoader
    from xuse.utils.logger import setup_logger
    from xuse.models import ScrapedTweet, AccountConfig
    from xuse.features.scraper.parsing import find_article_with_status_id, extract_status_id

config_loader_instance = ConfigLoader()
setup_logger(config_loader_instance)
logger = logging.getLogger(__name__)

class TweetEngagement:
    def __init__(self, browser_manager: BrowserManager, account_config: AccountConfig):
        self.browser_manager = browser_manager
        self.driver = self.browser_manager.get_driver()
        self.account_config = account_config
        self.config_loader = browser_manager.config_loader

    def _find_tweet_on_page(self, tweet_id: str) -> Optional[WebElement]:
        """
        Attempts to find a tweet article element by its ID within its URL.
        The status id is matched exactly (Python-side href extraction) so an
        id that merely prefixes another tweet's id cannot select the wrong
        article.
        """
        tweet_element = find_article_with_status_id(self.driver, str(tweet_id))
        if tweet_element is not None:
            logger.info(f"Found tweet element for ID {tweet_id} on page.")
            return tweet_element
        logger.warning(f"Tweet element with ID {tweet_id} not found on the current page.")
        return None

    async def like_tweet(self, tweet_id: str, tweet_url: Optional[str] = None) -> bool:
        """
        Likes a tweet given its ID. Navigates to the tweet URL if provided and necessary.
        """
        logger.info(f"Attempting to like tweet ID: {tweet_id}")
        if tweet_url is not None:
            tweet_url = str(tweet_url)

        original_url = None
        tweet_card_element = None

        try:
            if tweet_url:
                original_url = self.driver.current_url
                if extract_status_id(original_url) != str(tweet_id):
                    logger.info(f"Navigating to tweet URL: {tweet_url}")
                    if not self.browser_manager.navigate_to(tweet_url):
                        logger.error(
                            f"Navigation to {tweet_url} failed; aborting like for tweet {tweet_id}."
                        )
                        return False
                    time.sleep(3)
            
            tweet_card_element = self._find_tweet_on_page(tweet_id)
            
            if not tweet_card_element:
                if not tweet_url:
                    logger.error(f"Cannot like tweet {tweet_id}: Not found on page and no URL provided.")
                    return False
                logger.error(f"Tweet {tweet_id} not found even after navigating to {tweet_url}.")
                return False

            if tweet_card_element.find_elements(By.XPATH, './/button[@data-testid="unlike"]'):
                logger.info(f"Tweet {tweet_id} is already liked.")
                return True

            like_button = WebDriverWait(tweet_card_element, 10).until(
                EC.element_to_be_clickable((By.XPATH, './/button[@data-testid="like"]'))
            )
            like_button.click()
            logger.info(f"Clicked like button for tweet {tweet_id}.")

            try:
                WebDriverWait(tweet_card_element, 5).until(
                    EC.presence_of_element_located((By.XPATH, './/button[@data-testid="unlike"]'))
                )
                logger.info(f"Successfully liked tweet {tweet_id}.")
                return True
            except TimeoutException:
                logger.warning(f"Failed to confirm like for tweet {tweet_id} (button never flipped to 'unlike').")
                return False

        except TimeoutException:
            logger.error(f"Timeout while trying to like tweet {tweet_id}.")
            return False
        except ElementClickInterceptedException:
            logger.error(f"Like button click intercepted for tweet {tweet_id}. Possible overlay or popup.")
            return False
        except Exception as e:
            logger.error(f"Failed to like tweet {tweet_id}: {e}", exc_info=True)
            return False
        finally:
            pass

if __name__ == '__main__':
    import asyncio
    
    async def test_engagement():
        cfg_loader = ConfigLoader()
        accounts_data = cfg_loader.get_accounts_config()
        
        if not accounts_data:
            logger.error("No accounts configured in config/accounts.json. Cannot run engagement test.")
            return

        active_account_dict = next((acc for acc in accounts_data if acc.get("is_active", True)), None)
        if not active_account_dict:
            logger.error("No active accounts found in config/accounts.json.")
            return
            
        try:
            account = AccountConfig.model_validate(active_account_dict)
        except Exception as e:
            logger.error(f"Error creating AccountConfig model from dict for {active_account_dict.get('account_id')}: {e}")
            return

        bm = BrowserManager(account_config=active_account_dict) 
        engagement = TweetEngagement(browser_manager=bm, account_config=account)

        test_tweet_id = "1795000000000000000"
        test_tweet_user = "x"
        test_tweet_url = f"https://x.com/{test_tweet_user}/status/{test_tweet_id}" 

        if "1795000000000000000" == test_tweet_id or "someuser" == test_tweet_user or "x" == test_tweet_user :
            logger.warning("Placeholder tweet_id/URL/user detected in engagement test. Test will likely fail or target a non-existent tweet.")
            logger.warning("Please update test_tweet_id, test_tweet_user, and test_tweet_url in src/features/engagement.py with real, accessible values.")
            bm.close_driver()
            return

        try:
            logger.info(f"Testing engagement for account: {account.account_id}")
            logger.info(f"Attempting to like tweet: {test_tweet_url}")

            success = await engagement.like_tweet(tweet_id=test_tweet_id, tweet_url=test_tweet_url)
            logger.info(f"Like tweet operation result: {success}")

            if success:
                logger.info("Waiting a few seconds to observe the 'liked' state if checking manually...")
                time.sleep(5)
            
        except Exception as e:
            logger.error(f"Error during engagement test: {e}", exc_info=True)
        finally:
            logger.info("Closing browser manager after engagement test...")
            engagement.browser_manager.close_driver()
            logger.info("Engagement test finished.")

    if __name__ == '__main__':
         logger.info("To run the engagement test, uncomment 'asyncio.run(test_engagement())' at the end of the script and ensure placeholder tweet IDs/URLs are replaced with actual, accessible ones.")
