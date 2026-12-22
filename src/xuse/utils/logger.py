import logging
import logging.handlers
import sys
import json
from pathlib import Path
from typing import Optional

try:
    from ..core.config_loader import ConfigLoader, PROJECT_ROOT
except ImportError:
    sys.path.append(str(Path(__file__).resolve().parent.parent.parent))
    from xuse.core.config_loader import ConfigLoader, PROJECT_ROOT

def setup_logger(config_loader: Optional[ConfigLoader] = None, logger_name: Optional[str] = None):
    """
    Sets up a logger (root logger by default) based on configuration.
    This function should ideally be called once at application startup.
    """
    if config_loader is None:
        config_loader = ConfigLoader()

    default_log_level_str = config_loader.get_logging_setting('level', 'INFO').upper()
    default_log_format = config_loader.get_logging_setting(
        'format', 
        '%(asctime)s - %(name)s - %(levelname)s - %(module)s - %(funcName)s - %(message)s'
    )
    log_level = getattr(logging, default_log_level_str, logging.INFO)

    logger = logging.getLogger(logger_name)
    logger.setLevel(log_level)

    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
    
    if logger_name is not None:
        logger.propagate = config_loader.get_logging_setting('propagate', False)


    console_handler_config = config_loader.get_logging_setting('console_handler', {})
    if console_handler_config.get('enabled', True):
        console_log_level_str = console_handler_config.get('level', default_log_level_str).upper()
        console_log_format = console_handler_config.get('format', default_log_format)
        console_log_level = getattr(logging, console_log_level_str, log_level)

        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(console_log_level)
        console_handler.setFormatter(logging.Formatter(console_log_format))
        logger.addHandler(console_handler)

    file_handler_config = config_loader.get_logging_setting('file_handler', {})
    if file_handler_config.get('enabled', False):
        log_file_path_str = file_handler_config.get('path', 'logs/app.log')
        log_file_path = PROJECT_ROOT / log_file_path_str

        try:
            log_file_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            print(f"Error: Could not create log directory {log_file_path.parent}. File logging disabled. Error: {e}", file=sys.stderr)
            return

        file_log_level_str = file_handler_config.get('level', default_log_level_str).upper()
        file_log_format = file_handler_config.get('format', default_log_format)
        file_log_level = getattr(logging, file_log_level_str, log_level)

        rotation_type = file_handler_config.get('rotation_type', None)
        max_bytes = int(file_handler_config.get('max_bytes', 1024 * 1024 * 5))
        backup_count = int(file_handler_config.get('backup_count', 5))
        when = file_handler_config.get('when', 'midnight')
        interval = int(file_handler_config.get('interval', 1))

        if rotation_type == 'size':
            file_handler = logging.handlers.RotatingFileHandler(
                log_file_path, maxBytes=max_bytes, backupCount=backup_count, encoding='utf-8'
            )
        elif rotation_type == 'time':
            file_handler = logging.handlers.TimedRotatingFileHandler(
                log_file_path, when=when, interval=interval, backupCount=backup_count, encoding='utf-8'
            )
        else:
            file_handler = logging.FileHandler(log_file_path, encoding='utf-8')
        
        file_handler.setLevel(file_log_level)
        file_handler.setFormatter(logging.Formatter(file_log_format))
        logger.addHandler(file_handler)
    
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())


if __name__ == '__main__':
    mock_config_dir = PROJECT_ROOT / 'config'
    mock_settings_file = mock_config_dir / 'settings.json'
    mock_logs_dir = PROJECT_ROOT / 'logs'

    mock_config_dir.mkdir(parents=True, exist_ok=True)

    test_settings = {
        "logging": {
            "level": "DEBUG",
            "format": "%(asctime)s [%(levelname)-8s] %(name)s: %(message)s (%(filename)s:%(lineno)d)",
            "propagate": False,
            
            "console_handler": {
                "enabled": True,
                "level": "INFO",
                "format": "[%(levelname)-8s] %(name)s: %(message)s"
            },
            "file_handler": {
                "enabled": True,
                "path": "logs/test_app.log",
                "level": "DEBUG",
                "format": "%(asctime)s [%(levelname)-8s] %(name)s (%(module)s.%(funcName)s:%(lineno)d): %(message)s",
                "rotation_type": "size",
                "max_bytes": 10240,
                "backup_count": 3
            }
        }
    }
    with mock_settings_file.open('w') as f:
        json.dump(test_settings, f, indent=4)

    print(f"Mock 'settings.json' created at: {mock_settings_file}")
    print(f"Test logs will be written to: {mock_logs_dir / 'test_app.log'}")

    test_config_loader = ConfigLoader() 
    
    setup_logger(config_loader=test_config_loader)

    main_logger = logging.getLogger(__name__)
    another_logger = logging.getLogger('MyTestModule')

    main_logger.debug("This is a DEBUG message from __main__ logger. (Should appear in file, not console)")
    main_logger.info("This is an INFO message from __main__ logger. (Should appear in file and console)")
    main_logger.warning("This is a WARNING message from __main__ logger.")
    main_logger.error("This is an ERROR message from __main__ logger.")
    main_logger.critical("This is a CRITICAL message from __main__ logger.")

    another_logger.info("Info message from MyTestModule logger.")
    another_logger.debug("Debug message from MyTestModule logger (to file).")

    print("\nTesting log rotation (logging many small messages to 'logs/test_app.log')...")
    if test_settings["logging"]["file_handler"]["enabled"] and \
       test_settings["logging"]["file_handler"]["rotation_type"] == "size":
        for i in range(200):
            main_logger.debug(f"Rotation test message {i+1} - This is a somewhat long line to fill up the log file quickly for testing purposes.")
        print("Rotation test complete. Check 'logs' directory for 'test_app.log', 'test_app.log.1', etc.")
    else:
        print("File logging or size rotation not configured for this test run.")

    print("\nLogger test finished.")
