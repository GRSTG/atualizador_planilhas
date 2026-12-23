import os
import sys
from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

APP_URL = os.environ.get("STREAMLIT_APP_URL", "https://streamlit.app")

WAKE_BUTTON_XPATH = (
    "//button["
    "contains(normalize-space(.), 'Yes, get this app back up') "
    "or contains(normalize-space(.), 'Sim, vamos restaurar esse aplicativo')"
    "]"
)


def create_driver() -> webdriver.Chrome:
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1920,1080")
    return webdriver.Chrome(options=options)


def main() -> int:
    driver = create_driver()
    try:
        print(f"Abrindo {APP_URL}...")
        driver.get(APP_URL)

        try:
            wake_button = WebDriverWait(driver, 20).until(
                EC.element_to_be_clickable((By.XPATH, WAKE_BUTTON_XPATH))
            )
        except TimeoutException:
            print("Botao de repouso nao encontrado; o app ja parece estar ativo.")
            return 0

        print("App em modo de repouso. Clicando para restaurar...")
        wake_button.click()

        WebDriverWait(driver, 90).until(
            EC.invisibility_of_element_located((By.XPATH, WAKE_BUTTON_XPATH))
        )
        print("Solicitacao de restauracao concluida.")
        return 0
    finally:
        driver.quit()


if __name__ == "__main__":
    sys.exit(main())
