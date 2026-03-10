import asyncio
import json
import random
import logging
from datetime import datetime
from pathlib import Path
import pandas as pd
from playwright.async_api import async_playwright, Page, Browser
import threading
from collections import deque

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('crawler.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class QQAppCrawler:
    def __init__(self, data_dir: str = "data", max_apps: int = None, max_concurrent: int = 5):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(exist_ok=True)
        
        self.progress_file = self.data_dir / "progress.json"
        self.apps_file = self.data_dir / "apps.json"
        self.csv_file = self.data_dir / "apps.csv"
        
        self.progress = self.load_progress()
        self.apps = self.load_apps()
        
        self.max_apps = max_apps
        self.max_concurrent = max_concurrent
        self.no_new_count = 0
        self.max_no_new = 10
        self.scroll_delay = (1.0, 2.0)
        self.request_delay = (0.2, 0.5)
        
        self.lock = threading.Lock()
        self.category_queue = deque()
        self.active_browsers = 0
        self.stop_event = threading.Event()
        
    def load_progress(self) -> dict:
        if self.progress_file.exists():
            try:
                with open(self.progress_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if not data or not isinstance(data, dict):
                        return {
                            "categories": [],
                            "current_category_index": 0,
                            "total_apps": 0
                        }
                    if "categories" not in data:
                        data["categories"] = []
                    if "total_apps" not in data:
                        data["total_apps"] = 0
                    if "current_category_index" not in data:
                        data["current_category_index"] = 0
                    return data
            except (json.JSONDecodeError, Exception) as e:
                logger.warning(f"progress.json文件损坏，将重新开始: {e}")
                return {
                    "categories": [],
                    "current_category_index": 0,
                    "total_apps": 0
                }
        return {
            "categories": [],
            "current_category_index": 0,
            "total_apps": 0
        }
    
    def save_progress(self):
        with self.lock:
            with open(self.progress_file, 'w', encoding='utf-8') as f:
                json.dump(self.progress, f, ensure_ascii=False, indent=2)
    
    def load_apps(self) -> list:
        if self.apps_file.exists():
            try:
                with open(self.apps_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except json.JSONDecodeError as e:
                logger.warning(f"apps.json文件损坏，将重新开始: {e}")
                return []
        return []
    
    def save_apps(self, apps_list=None, filename=None):
        with self.lock:
            if apps_list is None:
                apps_list = self.apps
            if filename is None:
                filename = self.apps_file
            
            if isinstance(filename, Path):
                json_file = filename
                csv_file = filename.with_suffix('.csv')
            else:
                json_file = Path(filename)
                csv_file = json_file.with_suffix('.csv')
            
            with open(json_file, 'w', encoding='utf-8') as f:
                json.dump(apps_list, f, ensure_ascii=False, indent=2)
            
            df = pd.DataFrame(apps_list)
            df.to_csv(csv_file, index=False, encoding='utf-8-sig')
            logger.info(f"数据已保存到 CSV: {csv_file} (共 {len(apps_list)} 条)")
    
    async def init_browser(self, playwright) -> Browser:
        browser = await playwright.chromium.launch(
            headless=False,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--disable-dev-shm-usage',
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-images',
                '--disable-javascript-harmony-shipping',
                '--disable-features=VizDisplayCompositor',
                '--disable-features=IsolateOrigins',
                '--disable-features=BlockInsecurePrivateNetworkRequests',
                '--disable-gpu',
                '--disable-software-rasterizer',
            ]
        )
        
        context = await browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            locale='zh-CN',
            timezone_id='Asia/Shanghai'
        )
        
        await context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
            Object.defineProperty(navigator, 'plugins', {
                get: () => [1, 2, 3, 4, 5]
            });
            Object.defineProperty(navigator, 'languages', {
                get: () => ['zh-CN', 'zh', 'en']
            });
        """)
        
        return browser
    
    def get_categories(self) -> list:
        return [
            {'name': '生活', 'url': 'https://sj.qq.com/app/lifestyle'},
            {'name': '购物', 'url': 'https://sj.qq.com/app/shopping'},
            {'name': '视频', 'url': 'https://sj.qq.com/app/video'},
            {'name': '音乐', 'url': 'https://sj.qq.com/app/music'},
            {'name': '阅读', 'url': 'https://sj.qq.com/app/reading'},
            {'name': '摄影', 'url': 'https://sj.qq.com/app/photography'},
            {'name': '系统', 'url': 'https://sj.qq.com/app/system'},
            {'name': '工具', 'url': 'https://sj.qq.com/app/tools'},
            {'name': '社交', 'url': 'https://sj.qq.com/app/social'},
            {'name': '办公', 'url': 'https://sj.qq.com/app/office'},
            {'name': '教育', 'url': 'https://sj.qq.com/app/edu'},
            {'name': '理财', 'url': 'https://sj.qq.com/app/licai'},
            {'name': '交通出行', 'url': 'https://sj.qq.com/app/transportation'},
            {'name': '旅游出行', 'url': 'https://sj.qq.com/app/tourism'},
            {'name': '健康', 'url': 'https://sj.qq.com/app/health'},
            {'name': '美食', 'url': 'https://sj.qq.com/app/food'},
            {'name': '母婴', 'url': 'https://sj.qq.com/app/parenting'},
            {'name': '汽车', 'url': 'https://sj.qq.com/app/car'},
            {'name': '游戏辅助', 'url': 'https://sj.qq.com/app/game-assist'},
        ]
    
    async def scroll_and_get_apps(self, page: Page, category_name: str, category_url: str) -> list:
        logger.info(f"访问分类页面: {category_url}")
        
        try:
            await page.goto(category_url, wait_until='domcontentloaded', timeout=60000)
            await asyncio.sleep(random.uniform(0.3, 0.6))
            logger.info(f"页面加载成功: {category_url}")
            
            await page.wait_for_selector('body', timeout=10000)
            logger.info(f"页面元素加载完成，准备提取应用")
            
        except Exception as e:
            logger.error(f"页面加载失败: {e}")
            logger.error(f"分类: {category_name}, URL: {category_url}")
            logger.error(f"错误类型: {type(e).__name__}")
            return []
        
        seen_apps = set(app['packageName'] for app in self.apps)
        new_apps = []
        batch_apps = []
        
        scroll_count = 0
        no_change_count = 0
        use_shake_scroll = False
        
        category_file = self.data_dir / f"apps_{category_name}.json"
        
        while no_change_count < self.max_no_new:
            if self.max_apps and len(self.apps) >= self.max_apps:
                logger.info(f"已达到最大应用数量限制: {self.max_apps}")
                break
                
            scroll_count += 1
            before_count = len(new_apps)
            
            logger.info(f"第{scroll_count}次滚动开始 - '{category_name}', 当前已获取 {len(new_apps)} 个应用")
            
            if use_shake_scroll:
                logger.info(f"尝试上下滑动触发懒加载...")
                await self.shake_scroll(page)
            else:
                await self.smart_scroll(page)
            
            await asyncio.sleep(random.uniform(1.5, 2.5))
            
            try:
                apps = await self.extract_apps(page, category_name)
            except Exception as e:
                logger.error(f"提取应用失败: {e}")
                logger.error(f"分类: {category_name}, 滚动次数: {scroll_count}")
                apps = []
            
            for app in apps:
                if app['packageName'] not in seen_apps:
                    new_apps.append(app)
                    batch_apps.append(app)
                    seen_apps.add(app['packageName'])
                    self.apps.append(app)
                    
                    if self.max_apps and len(self.apps) >= self.max_apps:
                        break
            
            if len(batch_apps) >= 5:
                self.save_apps(batch_apps, category_file)
                batch_apps.clear()
            
            if len(new_apps) > before_count:
                self.save_apps(new_apps, category_file)
                batch_apps.clear()
                no_change_count = 0
                use_shake_scroll = False
                logger.info(f"第{scroll_count}次滚动 - '{category_name}' 新增 {len(new_apps) - before_count} 个 (总计: {len(self.apps)})")
            else:
                no_change_count += 1
                if no_change_count >= 3 and not use_shake_scroll:
                    logger.info(f"连续{no_change_count}次无新应用，尝试上下滑动...")
                    use_shake_scroll = True
                elif no_change_count >= self.max_no_new:
                    logger.warning(f"连续{no_change_count}次无新应用，停止该分类")
                    break
                    break
            
            await asyncio.sleep(random.uniform(*self.scroll_delay))
            
        if batch_apps:
            self.save_apps(batch_apps, category_file)
            batch_apps.clear()
        
        return new_apps
    
    async def smart_scroll(self, page: Page):
        try:
            await page.evaluate("""
                async () => {
                    const scrollHeight = document.documentElement.scrollHeight;
                    const clientHeight = window.innerHeight;
                    const scrollStep = Math.min(500, clientHeight / 2);
                    
                    let currentScroll = window.scrollY;
                    
                    for (let i = 0; i < 5; i++) {
                        currentScroll += scrollStep;
                        window.scrollTo({
                            top: currentScroll,
                            behavior: 'smooth'
                        });
                        await new Promise(resolve => setTimeout(resolve, 200));
                    }
                    
                    await new Promise(resolve => setTimeout(resolve, 500));
                    
                    window.scrollTo({
                        top: scrollHeight,
                        behavior: 'smooth'
                    });
                    
                    await new Promise(resolve => setTimeout(resolve, 300));
                    
                    window.scrollTo({
                        top: scrollHeight - 200,
                        behavior: 'smooth'
                    });
                }
            """)
        except Exception as e:
            logger.error(f"滚动失败: {e}")
    
    async def shake_scroll(self, page: Page):
        try:
            await page.evaluate("""
                async () => {
                    const scrollHeight = document.documentElement.scrollHeight;
                    const clientHeight = window.innerHeight;
                    
                    const currentY = window.scrollY;
                    const upDistance = Math.min(300, currentY);
                    const downDistance = Math.min(300, scrollHeight - currentY - clientHeight);
                    
                    for (let i = 0; i < 3; i++) {
                        window.scrollTo({
                            top: currentY - upDistance,
                            behavior: 'smooth'
                        });
                        await new Promise(resolve => setTimeout(resolve, 400));
                        
                        window.scrollTo({
                            top: currentY + downDistance,
                            behavior: 'smooth'
                        });
                        await new Promise(resolve => setTimeout(resolve, 400));
                        
                        window.scrollTo({
                            top: currentY,
                            behavior: 'smooth'
                        });
                        await new Promise(resolve => setTimeout(resolve, 300));
                    }
                    
                    window.scrollTo({
                        top: scrollHeight,
                        behavior: 'smooth'
                    });
                    await new Promise(resolve => setTimeout(resolve, 500));
                }
            """)
        except Exception as e:
            logger.error(f"上下滑动失败: {e}")
    
    async def extract_apps(self, page: Page, page_category: str) -> list:
        apps = []
        
        try:
            app_elements = await page.evaluate("""
                () => {
                    const results = [];
                    const seenPackages = new Set();
                    
                    const selectors = [
                        '[class*="item"]',
                        '[class*="app"]',
                        '[class*="card"]',
                        '.icon-item',
                        'li',
                        'a[href*="appdetail"]'
                    ];
                    
                    let elements = [];
                    selectors.forEach(sel => {
                        try {
                            document.querySelectorAll(sel).forEach(el => elements.push(el));
                        } catch(e) {}
                    });
                    
                    elements.forEach(item => {
                        try {
                            const link = item.tagName === 'A' ? item : item.querySelector('a');
                            if (!link || !link.href) return;
                            
                            const href = link.href;
                            let packageName = '';
                            
                            if (href.includes('packageName=')) {
                                packageName = href.split('packageName=')[1].split('&')[0];
                            } else if (href.includes('/appdetail/')) {
                                const match = href.match(/\\/appdetail\\/([^?\\/]+)/);
                                if (match) packageName = match[1];
                            }
                            
                            if (!packageName || seenPackages.has(packageName)) return;
                            seenPackages.add(packageName);
                            
                            let name = '';
                            let category = '';
                            
                            const nameSelectors = [
                                '[class*="name"]', 
                                '[class*="title"]',
                                'span',
                                'p'
                            ];
                            
                            for (const sel of nameSelectors) {
                                const nameEl = link.querySelector(sel) || item.querySelector(sel);
                                if (nameEl && nameEl.textContent.trim()) {
                                    name = nameEl.textContent.trim();
                                    break;
                                }
                            }
                            
                            if (!name || name.length > 50) {
                                name = link.textContent.trim();
                            }
                            
                            const categorySelectors = [
                                '[class*="tag"]',
                                '[class*="category"]',
                                '[class*="type"]',
                                '[class*="label"]',
                                '.tag',
                                '.category'
                            ];
                            
                            for (const sel of categorySelectors) {
                                const catEl = item.querySelector(sel);
                                if (catEl && catEl.textContent.trim()) {
                                    category = catEl.textContent.trim();
                                    break;
                                }
                            }
                            
                            if (name && packageName) {
                                results.push({ 
                                    name: name.substring(0, 100), 
                                    packageName,
                                    category: category || '未知'
                                });
                            }
                        } catch(e) {}
                    });
                    
                    return results;
                }
            """)
            
            for app in app_elements:
                apps.append({
                    'name': app['name'],
                    'packageName': app['packageName'],
                    'category': app['category']
                })
                
        except Exception as e:
            logger.error(f"提取应用失败: {e}")
        
        return apps
    
    async def worker(self, playwright, worker_id: int):
        browser = await self.init_browser(playwright)
        queue_empty_count = 0
        
        try:
            while not self.stop_event.is_set():
                if self.max_apps and len(self.apps) >= self.max_apps:
                    logger.info(f"Worker {worker_id}: 已达到最大应用数量限制")
                    break
                
                if not self.category_queue:
                    queue_empty_count += 1
                    if queue_empty_count >= 20:
                        logger.info(f"Worker {worker_id}: 队列为空且等待超时，退出 worker")
                        break
                    if queue_empty_count % 10 == 0:
                        logger.info(f"Worker {worker_id}: 队列为空，等待中... (已等待 {queue_empty_count} 次，队列剩余 {len(self.category_queue)} 个)")
                    await asyncio.sleep(0.5)
                    continue
                
                queue_empty_count = 0
                
                category = self.category_queue.popleft()
                logger.info(f"Worker {worker_id}: 从队列获取分类: {category['name']}, 剩余 {len(self.category_queue)} 个分类")
                
                logger.info(f"Worker {worker_id}: 开始爬取分类: {category['name']}")
                
                try:
                    page = await browser.new_page()
                    new_apps = await self.scroll_and_get_apps(
                        page, 
                        category['name'],
                        category['url']
                    )
                    
                    try:
                        progress_data = {
                            "categories": self.progress["categories"] + [category['name']],
                            "total_apps": len(self.apps),
                            "current_category_index": self.progress.get("current_category_index", 0)
                        }
                        with self.lock:
                            self.progress = progress_data
                            with open(self.progress_file, 'w', encoding='utf-8') as f:
                                json.dump(self.progress, f, ensure_ascii=False, indent=2)
                    except Exception as e:
                        logger.error(f"Worker {worker_id}: 更新进度失败: {e}")
                        logger.error(f"Worker {worker_id}: 错误详情: {traceback.format_exc()}")
                    
                    logger.info(f"Worker {worker_id}: 分类 '{category['name']}' 完成，新增 {len(new_apps)} 个应用")
                    
                    await page.close()
                    
                except Exception as e:
                    logger.error(f"Worker {worker_id}: 爬取分类 '{category['name']}' 失败: {e}")
                    logger.error(f"Worker {worker_id}: 错误详情: {traceback.format_exc()}")
                    logger.error(f"Worker {worker_id}: 继续处理下一个分类...")
                    self.save_apps()
                    self.save_progress()
                    continue
                
                await asyncio.sleep(random.uniform(*self.request_delay))
            
        except Exception as e:
            logger.error(f"Worker {worker_id}: 发生错误: {e}")
            logger.error(f"Worker {worker_id}: 错误详情: {traceback.format_exc()}")
        finally:
            await browser.close()
            logger.info(f"Worker {worker_id}: 浏览器已关闭")
    
    async def run(self):
        categories = self.get_categories()
        processed_categories = set(self.progress.get("categories", []))
        
        pending_categories = [c for c in categories if c['name'] not in processed_categories]
        
        for category in pending_categories:
            self.category_queue.append(category)
        
        logger.info(f"共 {len(categories)} 个分类，待处理 {len(self.category_queue)} 个")
        logger.info(f"最大并发数: {self.max_concurrent}")
        if self.max_apps:
            logger.info(f"最大应用数量限制: {self.max_apps}")
        
        async with async_playwright() as playwright:
            tasks = []
            for i in range(self.max_concurrent):
                task = self.worker(playwright, i)
                tasks.append(task)
            
            results = await asyncio.gather(*tasks, return_exceptions=True)
            
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    logger.error(f"Worker {i} 发生异常: {result}")
            
            self.save_apps()
            logger.info(f"爬取完成! 共获取 {len(self.apps)} 个应用")
            logger.info(f"CSV文件: {self.csv_file}")


async def main():
    crawler = QQAppCrawler(data_dir="data", max_concurrent=3)
    await crawler.run()


if __name__ == "__main__":
    asyncio.run(main())
