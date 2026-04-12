import re
import time
import random
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
from bs4 import BeautifulSoup
from typing import Dict, List, Optional, Union

def parse_license_plate(plate: str) -> Dict[str, str]:
    cleaned = re.sub(r'[\s\-]+', '', plate.upper())
    lat_to_cyr = {
        'A': 'А', 'B': 'В', 'E': 'Е', 'K': 'К', 'M': 'М',
        'H': 'Н', 'O': 'О', 'P': 'Р', 'C': 'С', 'T': 'Т',
        'Y': 'У', 'X': 'Х'
    }
    cleaned_cyr = ''.join(lat_to_cyr.get(ch, ch) for ch in cleaned)
    pattern = r'^([АВЕКМНОРСТУХ])(\d{3})([АВЕКМНОРСТУХ]{2})(\d{2,3})$'
    match = re.match(pattern, cleaned_cyr)
    if not match:
        raise ValueError(f'Неверный формат номера: {plate}')
    series1, number, series2, region = match.groups()
    return {'series1': series1, 'number': number, 'series2': series2, 'region': region}

def parse_car_info(soup: BeautifulSoup, plate_str: str) -> Dict:
    car_title = soup.find('div', class_='car_info__title')
    result = {
        'type': 'detailed',
        'plate': plate_str,
        'model_year': car_title.get_text(strip=True) if car_title else None,
        'specs': [],
        'ownership_periods': [],
        'full_report_url': None,
    }
    specs_container = soup.find('div', class_='car_info__specifications')
    if specs_container:
        for spec in specs_container.find_all('div', class_='car_info__specification'):
            result['specs'].append(spec.get_text(strip=True))
        mobile = specs_container.find('div', class_='mobile')
        if mobile:
            result['specs'].extend(s.strip() for s in mobile.get_text(strip=True).split(','))
    for period in soup.find_all('div', class_='car_info__ownership-period'):
        result['ownership_periods'].append(period.get_text(strip=True))
    report_link = soup.find('a', href=re.compile(r'vin\.drom\.ru/report/'))
    if report_link:
        result['full_report_url'] = report_link['href']
    return result

def check_captcha(driver) -> bool:
    html = driver.page_source
    soup = BeautifulSoup(html, 'html.parser')
    if soup.find('div', class_='ng-captcha-wrapper'):
        return True
    if soup.find('iframe', src=re.compile(r'recaptcha')):
        return True
    if soup.find('div', id='recaptcha'):
        return True
    return False

def human_delay(min_sec=0.5, max_sec=2.0):
    time.sleep(random.uniform(min_sec, max_sec))

def create_driver(headless: bool = False) -> webdriver.Chrome:
    chrome_options = Options()
    if headless:
        chrome_options.add_argument('--headless=new')
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    chrome_options.add_argument('--disable-blink-features=AutomationControlled')
    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    chrome_options.add_experimental_option('useAutomationExtension', False)
    chrome_options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=chrome_options)
    driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    return driver

def search_plate_selenium(plate: str, headless: bool = False, max_attempts: int = 5) -> Union[Dict, List[Dict], None]:
    try:
        parts = parse_license_plate(plate)
    except ValueError as e:
        print(f'❌ {e}')
        return None

    for attempt in range(1, max_attempts + 1):
        print(f'\n🔄 Попытка {attempt} из {max_attempts}...')
        driver = create_driver(headless)

        try:
            print('🌐 Открываем главную страницу...')
            driver.get('https://www.nomerogram.ru/')
            time.sleep(3)  # Даём странице полностью загрузиться

            if check_captcha(driver):
                print('⚠️ Капча обнаружена на главной. Перезапуск.')
                driver.quit()
                time.sleep(random.uniform(5, 10))
                continue

            # Сохраняем исходное состояние для сравнения
            initial_html = driver.page_source
            initial_soup = BeautifulSoup(initial_html, 'html.parser')
            initial_items = initial_soup.find_all('a', class_='ng-item')
            initial_item_count = len(initial_items)
            had_car_info = initial_soup.find('div', class_='car_info__title') is not None

            print('⌨️ Вводим номер...')
            field1 = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, 'input[name="series1"]'))
            )
            field1.clear()
            human_delay(0.2, 0.5)
            field1.send_keys(parts['series1'])

            field_num = driver.find_element(By.CSS_SELECTOR, 'input[name="number"]')
            field_num.clear()
            human_delay(0.2, 0.5)
            field_num.send_keys(parts['number'])

            field2 = driver.find_element(By.CSS_SELECTOR, 'input[name="series2"]')
            field2.clear()
            human_delay(0.2, 0.5)
            field2.send_keys(parts['series2'])

            field_reg = driver.find_element(By.CSS_SELECTOR, 'input[name="region"]')
            field_reg.clear()
            human_delay(0.2, 0.5)
            field_reg.send_keys(parts['region'])

            human_delay(1.0, 2.0)
            print('🔍 Нажимаем "Искать"...')
            search_btn = driver.find_element(By.CSS_SELECTOR, 'button[type="submit"]')
            search_btn.click()

            # Ждём изменения состояния страницы
            print('⏳ Ожидаем результатов поиска...')
            result_type = None
            try:
                # Ждём появления детальной информации (до 15 сек)
                WebDriverWait(driver, 15).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, '.car_info__title'))
                )
                print('✅ Появилась детальная информация.')
                result_type = 'detailed'
            except:
                # Если детальной информации нет, ждём изменения количества элементов галереи или появления капчи
                try:
                    WebDriverWait(driver, 10).until(
                        lambda d: len(d.find_elements(By.CSS_SELECTOR, 'a.ng-item')) != initial_item_count or
                                  check_captcha(d) or
                                  d.find_element(By.CSS_SELECTOR, '.ng-notice[style*="display: block"]')
                    )
                    if check_captcha(driver):
                        print('⚠️ Появилась капча.')
                        driver.quit()
                        time.sleep(random.uniform(7, 12))
                        continue
                    # Проверим, не появилась ли детальная информация (вдруг селектор не сработал)
                    if driver.find_elements(By.CSS_SELECTOR, '.car_info__title'):
                        result_type = 'detailed'
                    else:
                        print('🔄 Количество элементов галереи изменилось.')
                        result_type = 'gallery'
                except:
                    print('⚠️ Изменений не обнаружено за отведённое время.')
                    # Проверим капчу ещё раз
                    if check_captcha(driver):
                        print('⚠️ Капча обнаружена.')
                        driver.quit()
                        time.sleep(random.uniform(7, 12))
                        continue
                    # Возможно, сайт просто не отреагировал, пробуем ещё раз
                    driver.quit()
                    time.sleep(random.uniform(3, 5))
                    continue

            # Дополнительная пауза для завершения AJAX
            time.sleep(1.5)

            html = driver.page_source
            soup = BeautifulSoup(html, 'html.parser')

            if result_type == 'detailed':
                result = parse_car_info(soup, f"{parts['series1']}{parts['number']}{parts['series2']} {parts['region']}")
                driver.quit()
                return result
            elif result_type == 'gallery':
                items = soup.find_all('a', class_='ng-item')
                gallery = []
                for item in items:
                    href = item.get('href')
                    full_url = f'https://www.nomerogram.ru{href}' if href else None
                    img = item.find('img')
                    img_url = img.get('src') if img else None
                    number_div = item.find('div', class_='ng-number__number')
                    number_text = ''
                    if number_div:
                        inner_div = number_div.find('div')
                        if inner_div:
                            number_text = inner_div.get_text(strip=True)
                    region_div = item.find('div', class_='ng-number__region')
                    region_text = ''
                    if region_div:
                        inner_div = region_div.find('div')
                        if inner_div:
                            region_text = inner_div.get_text(strip=True)
                    full_plate = f'{number_text} {region_text}'.strip()
                    gallery.append({
                        'plate': full_plate,
                        'url': full_url,
                        'image': img_url
                    })
                driver.quit()
                return gallery
            else:
                # Проверим, может быть всё-таки есть детальная информация
                car_title = soup.find('div', class_='car_info__title')
                if car_title:
                    result = parse_car_info(soup, f"{parts['series1']}{parts['number']}{parts['series2']} {parts['region']}")
                    driver.quit()
                    return result
                # Ищем сообщение об ошибке
                notice = soup.find('div', class_='ng-notice')
                if notice and notice.get('style') != 'display: none;':
                    notice_text = notice.get_text(strip=True)
                    print(f'⚠️ Уведомление: {notice_text}')
                    if 'не найд' in notice_text.lower():
                        print('❌ Номер не найден.')
                        driver.quit()
                        return None
                print('⚠️ Не удалось определить результат.')
                driver.quit()
                time.sleep(random.uniform(3, 5))

        except Exception as e:
            print(f'❌ Ошибка в попытке {attempt}: {e}')
            driver.quit()
            time.sleep(random.uniform(5, 8))

    print('❌ Все попытки исчерпаны.')
    return None

def main():
    plate = input('Введите госномер: ').strip()
    if not plate:
        return

    result = search_plate_selenium(plate, headless=True, max_attempts=5)

    if result is None:
        print('❌ Поиск не дал результатов.')
        return

    if isinstance(result, list):
        print(f'\n{"="*60}')
        print(f'📸 Найдено {len(result)} записей в галерее:')
        for i, item in enumerate(result, 1):
            print(f'\n{i}. Номер: {item["plate"]}')
            print(f'   Ссылка: {item["url"]}')
            print(f'   Фото: {item["image"]}')
        print(f'{"="*60}')
    else:
        print('\n' + '='*60)
        print(f"🚗 {result['model_year']}")
        print(f"📌 Номер: {result['plate']}")
        if result['specs']:
            print(f"🔧 Характеристики: {', '.join(result['specs'])}")
        if result['ownership_periods']:
            print("📅 Периоды регистрации:")
            for p in result['ownership_periods']:
                print(f"   • {p}")
        if result['full_report_url']:
            print(f"📄 Полный отчёт: {result['full_report_url']}")
        print('='*60)

if __name__ == '__main__':
    main()