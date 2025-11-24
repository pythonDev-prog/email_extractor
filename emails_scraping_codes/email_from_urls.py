import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup
import re
import time
from urllib.parse import urlparse, urljoin
import pandas as pd
import logging
import random
import os
import sys
import argparse

# --- Configuration ---
CONNECT_TIMEOUT = 15
READ_TIMEOUT = 25
MIN_REQUEST_DELAY = 2.0
MAX_REQUEST_DELAY = 4.5

EMAIL_REGEX = r"mailto:([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})|([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})"
SIMPLE_EMAIL_VALIDATION_REGEX = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"

CONTACT_KEYWORDS = [
    'contact', 'about', 'team', 'legal', 'privacy', 'support', 'imprint',
    'impressum', 'enquire', 'inquire', 'career', 'press', 'media'
]

# User agents
USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:124.0) Gecko/20100101 Firefox/124.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 Edg/123.0.0.0',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15',
]


def get_default_headers():
    """Returns default HTTP headers for requests."""
    return {
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
        'Accept-Language': 'en-US,en;q=0.9',
        'Accept-Encoding': 'gzip, deflate, br',
        'Upgrade-Insecure-Requests': '1',
        'Sec-Ch-Ua': '"Google Chrome";v="123", "Not:A-Brand";v="8", "Chromium";v="123"',
        'Sec-Ch-Ua-Mobile': '?0',
        'Sec-Ch-Ua-Platform': '"Windows"',
        'Sec-Fetch-Dest': 'document',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Site': 'none',
        'Sec-Fetch-User': '?1',
    }


def setup_logging():
    """Configures logging."""
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


def get_random_user_agent():
    """Returns a random user agent string."""
    return random.choice(USER_AGENTS)


def create_session():
    """Creates a requests session with retry logic."""
    session = requests.Session()
    retries = Retry(total=3, backoff_factor=0.5, status_forcelist=[500, 502, 503, 504])
    adapter = HTTPAdapter(max_retries=retries)
    session.mount('http://', adapter)
    session.mount('https://', adapter)
    return session


def read_companies_from_excel(filepath, company_col, url_col):
    """
    Reads company names and URLs from an Excel file.

    Args:
        filepath (str): The path to the Excel file.
        company_col (str): The name of the column containing company names.
        url_col (str): The name of the column containing URLs.

    Returns:
        list: A list of dictionaries, each with 'name' and 'url' keys,
              or None if an error occurs.
    """
    companies_data = []
    if not os.path.isfile(filepath):
        logging.error(f"Error: Input file '{filepath}' not found.")
        return None

    try:
        df = pd.read_excel(filepath, engine='openpyxl')
        logging.info(f"Reading data from: {filepath}")
        logging.info(f"Read {len(df)} rows.")

        if company_col not in df.columns:
            logging.error(f"Error: Column '{company_col}' not found. Available: {list(df.columns)}")
            return None
        if url_col not in df.columns:
            logging.error(f"Error: Column '{url_col}' not found. Available: {list(df.columns)}")
            return None

        for index, row in df.iterrows():
            company_name_val = row.get(company_col)
            url_val = row.get(url_col)

            company_name = str(company_name_val).strip() if pd.notna(company_name_val) else None
            url = str(url_val).strip() if pd.notna(url_val) else None

            if company_name and url:
                companies_data.append({'name': company_name, 'url': url})
            elif company_name:
                logging.warning(f"Row {index + 2}: Skipping '{company_name}' due to missing URL.")

        logging.info(f"Found {len(companies_data)} valid entries.")
        return companies_data

    except ImportError:
        logging.error("Error: `openpyxl` is required. Install it: pip install openpyxl")
        return None
    except Exception as e:
        logging.error(f"Error reading Excel file {filepath}: {e}", exc_info=True)
        return None


def get_page_content(session, url, referer=None):
    """
    Fetches page content using the provided session.

    Args:
        session (requests.Session): The requests session to use.
        url (str): The URL to fetch.
        referer (str, optional): The referer URL for the request. Defaults to None.

    Returns:
        tuple: A tuple containing (BeautifulSoup object, final_url) if successful,
               otherwise (None, original_url or final_url if redirect occurred).
    """
    headers = get_default_headers()
    headers['User-Agent'] = get_random_user_agent()
    if referer and urlparse(referer).scheme in ['http', 'https']:
        headers['Referer'] = referer
        headers['Sec-Fetch-Site'] = 'same-origin' if urlparse(url).netloc == urlparse(referer).netloc else 'cross-site'
    else:
        headers['Sec-Fetch-Site'] = 'none'

    try:
        response = session.get(url, headers=headers, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), allow_redirects=True)
        response.raise_for_status()
        
        content_type = response.headers.get('content-type', '').lower()
        if 'html' not in content_type:
            logging.warning(f"Skipping non-HTML content at {response.url}")
            return None, response.url

        response.encoding = response.apparent_encoding
        content = response.text
        if len(content) > 7_000_000:  # 7MB limit
            logging.warning(f"Skipping large page (>7MB) at {response.url}")
            return None, response.url

        soup = BeautifulSoup(content, 'lxml')
        return soup, response.url

    except requests.exceptions.RequestException as e:
        logging.error(f"Error fetching {url}: {e}")
        return None, url
    except Exception as e:
        logging.error(f"Unexpected error processing {url}: {e}")
        return None, url


def decode_cf_email(encoded_string):
    """
    Decodes Cloudflare-protected email addresses.

    Args:
        encoded_string (str): The Cloudflare encoded email string.

    Returns:
        str: The decoded email address, or None if decoding fails.
    """
    try:
        r = int(encoded_string[:2], 16)
        email = ''.join([chr(int(encoded_string[i:i+2], 16) ^ r) for i in range(2, len(encoded_string), 2)])
        return email
    except (ValueError, TypeError, IndexError):
        return None


def extract_emails_from_soup(soup, source_url):
    """
    Extracts email addresses from a BeautifulSoup object.

    Args:
        soup (BeautifulSoup): The parsed HTML content.
        source_url (str): The URL from which the content was fetched (for logging).

    Returns:
        set: A set of unique email addresses found.
    """
    emails_found = set()
    if not soup:
        return emails_found

    common_filters = [
        '.png', '.jpg', '.jpeg', '.gif', '.webp', '.css', '.js', '.svg', '.woff',
        '.ttf', '.pdf', '.doc', '.docx', '.zip', '@example.', '@domain.',
        '@yourdomain.', 'sentry.io', 'wixpress.', '.wix.com', 'example.com',
        'email.com', 'email.net', 'domain.com', 'localhost', 'example.org',
        'test.com', 'test.org', 'test.net', 'email@...'
    ]

    # 1. Mailto links
    for a_tag in soup.find_all('a', href=True):
        href = a_tag.get('href', '')
        if isinstance(href, str) and href.lower().startswith('mailto:'):
            potential_email = href[7:].split('?')[0].strip().lower()
            if potential_email and re.fullmatch(SIMPLE_EMAIL_VALIDATION_REGEX, potential_email):
                if not any(filt in potential_email for filt in common_filters):
                    emails_found.add(potential_email)

    # 2. Cloudflare emails (data-cfemail)
    for span in soup.find_all('span', class_='__cf_email__', attrs={'data-cfemail': True}):
        encoded_str = span.get('data-cfemail')
        if encoded_str:
            decoded_email = decode_cf_email(encoded_str)
            if decoded_email:
                decoded_email = decoded_email.lower()
                if re.fullmatch(SIMPLE_EMAIL_VALIDATION_REGEX, decoded_email):
                    if not any(filt in decoded_email for filt in common_filters):
                        emails_found.add(decoded_email)

    # 3. Cloudflare emails (href protection)
    for a_tag in soup.find_all('a', href=True):
        href = a_tag.get('href', '')
        if isinstance(href, str) and '/cdn-cgi/l/email-protection#' in href:
            try:
                encoded_str = href.split('#')[-1]
                if encoded_str:
                    decoded_email = decode_cf_email(encoded_str)
                    if decoded_email:
                        decoded_email = decoded_email.lower()
                        if re.fullmatch(SIMPLE_EMAIL_VALIDATION_REGEX, decoded_email):
                            if not any(filt in decoded_email for filt in common_filters):
                                emails_found.add(decoded_email)
            except Exception:
                pass # Ignore errors during Cloudflare href decoding

    # 4. Plain text regex
    try:
        page_text = soup.get_text(separator=' ')
        replacements = {
            ' [at] ': '@', ' [dot] ': '.', '(at)': '@', '(dot)': '.',
            ' AT ': '@', ' DOT ': '.', ' at ': '@', ' dot ': '.',
            '@': '@', '.': '.', ' AT<0xC2><0xA0>': '@',
        }
        for old, new in replacements.items():
            page_text = page_text.replace(old, new)
            
        for match in re.finditer(EMAIL_REGEX, page_text):
            email = (match.group(1) or match.group(2))
            if email:
                email = email.strip().lower()
                if re.fullmatch(SIMPLE_EMAIL_VALIDATION_REGEX, email):
                    if not any(filt in email for filt in common_filters):
                        emails_found.add(email)
    except Exception as e:
        logging.error(f"Error extracting text from {source_url}: {e}")

    return emails_found


def crawl_site_for_emails(session, start_url, base_domain, max_depth):
    """
    Crawls a website up to max_depth to find emails.

    Args:
        session (requests.Session): The requests session to use.
        start_url (str): The initial URL to start crawling from.
        base_domain (str): The base domain to restrict crawling to.
        max_depth (int): The maximum depth to crawl.

    Returns:
        dict: A dictionary where keys are found email addresses and values are
              the source URLs where they were found.
    """
    found_emails_with_sources = {}
    urls_to_visit_queue = [(start_url, 0, None)]
    visited_urls = set()

    while urls_to_visit_queue:
        current_url, current_depth, referer_url = urls_to_visit_queue.pop(0)
        
        parsed_current = urlparse(current_url)
        url_key = urljoin(current_url, parsed_current.path)
        if parsed_current.query:
            url_key += '?' + parsed_current.query

        if url_key in visited_urls or current_depth > max_depth:
            continue

        logging.info(f"Crawling (Depth {current_depth}/{max_depth}): {current_url}")
        visited_urls.add(url_key)

        delay = random.uniform(MIN_REQUEST_DELAY, MAX_REQUEST_DELAY)
        time.sleep(delay)

        soup, final_url = get_page_content(session, current_url, referer=referer_url)
        actual_source_url = final_url or current_url

        if soup:
            page_emails = extract_emails_from_soup(soup, actual_source_url)
            if page_emails:
                logging.info(f"Found {len(page_emails)} emails on {actual_source_url}")
                for email in page_emails:
                    if email not in found_emails_with_sources:
                        found_emails_with_sources[email] = actual_source_url

            if current_depth < max_depth:
                current_page_domain = urlparse(actual_source_url).netloc
                if current_page_domain == base_domain:
                    for link in soup.find_all('a', href=True):
                        href = link.get('href', '').strip()
                        if not href or href.startswith('#') or href.lower().startswith(('mailto:', 'tel:', 'javascript:')):
                            continue

                        abs_url = urljoin(actual_source_url, href)
                        parsed_link = urlparse(abs_url)
                        
                        # Normalize URL key for visited check
                        next_url_key = urljoin(abs_url, parsed_link.path)
                        if parsed_link.query:
                            next_url_key += '?' + parsed_link.query

                        if (parsed_link.scheme in ['http', 'https'] and
                            parsed_link.netloc == base_domain and
                            not any(parsed_link.path.lower().endswith(ext) for ext in ['.pdf', '.jpg', '.png', '.zip', '.docx', '.gif', '.webp', '.xml', '.css', '.js', '.svg', '.woff', '.ttf', '.exe', '.dmg', '.mp4', '.mp3', '.avi']) and
                            next_url_key not in visited_urls and
                            (next_url_key not in [u_key for u_key, _, _ in urls_to_visit_queue])): # Check if already in queue
                            
                            link_text = link.get_text(strip=True).lower()
                            path_lower = parsed_link.path.lower()
                            query_lower = parsed_link.query.lower()

                            if any(keyword in path_lower or keyword in query_lower or keyword in link_text for keyword in CONTACT_KEYWORDS):
                                urls_to_visit_queue.append((abs_url, current_depth + 1, actual_source_url))
                else:
                    logging.warning(f"Left base domain {base_domain} at {actual_source_url}")
        else:
            logging.warning(f"Failed to get content for {current_url}, cannot process.")

    return found_emails_with_sources


def main():
    """
    Main function to parse arguments, read company data, crawl websites,
    and save extracted emails.
    """
    setup_logging()
    
    parser = argparse.ArgumentParser(description="Extract emails from company websites.")
    parser.add_argument("input_file", help="Path to the input Excel file.")
    parser.add_argument("--output", default="company_emails.xlsx", help="Path to the output Excel file (default: company_emails.xlsx).")
    parser.add_argument("--depth", type=int, default=1, help="Maximum crawl depth (0 for provided URL only, 1 for URL + linked pages, etc.) (default: 1).")
    parser.add_argument("--company-col", default="Company Name", help="Column name for Company Name in the input Excel file (default: 'Company Name').")
    parser.add_argument("--url-col", default="url", help="Column name for URL in the input Excel file (default: 'url').")
    
    args = parser.parse_args()

    companies_list = read_companies_from_excel(args.input_file, args.company_col, args.url_col)
    if not companies_list:
        logging.error("No valid data found in the input file. Exiting.")
        sys.exit(1)

    results_list = []
    logging.info(f"Starting email extraction process for {len(companies_list)} companies...")

    for i, company_data in enumerate(companies_list):
        company_name = company_data['name']
        original_url = company_data['url']
        logging.info(f"\n--- Processing {i+1}/{len(companies_list)}: {company_name} ({original_url}) ---")

        base_domain = None
        found_emails_dict = {}
        session = create_session()
        process_status = "URL Validation Pending"

        try:
            crawl_start_url = original_url if original_url.startswith(('http://', 'https://')) else f"https://{original_url}"
            parsed_uri = urlparse(crawl_start_url)
            
            if parsed_uri.scheme and parsed_uri.netloc:
                base_domain = parsed_uri.netloc
                process_status = "Ready to Crawl"
                logging.info(f"Processing URL: {crawl_start_url} (Base Domain: {base_domain})")
                found_emails_dict = crawl_site_for_emails(session, crawl_start_url, base_domain, args.depth)
                process_status = "Crawling Finished"
            else:
                process_status = "Invalid URL Provided"
                logging.error(f"Could not parse valid URL/domain from '{crawl_start_url}'. Skipping crawl.")

        except Exception as e:
            logging.error(f"Critical error processing {company_name} (URL: {original_url}): {e}", exc_info=True)
            process_status = f"Processing Error ({type(e).__name__})"
        finally:
            session.close()

        if found_emails_dict:
            logging.info(f"SUCCESS: Found {len(found_emails_dict)} emails for {company_name}.")
            for email, source in found_emails_dict.items():
                results_list.append({
                    "Company Name": company_name,
                    "Email": email,
                    "Source URL": source,
                    "Input URL": original_url,
                    "Base Domain": base_domain or "N/A",
                    "Status": "Email Found"
                })
        else:
            logging.warning(f"INFO: No emails found for {company_name}. Final Status: {process_status}")
            results_list.append({
                "Company Name": company_name,
                "Email": "Not Found",
                "Source URL": "N/A",
                "Input URL": original_url,
                "Base Domain": base_domain or "N/A",
                "Status": process_status
            })

    if results_list:
        logging.info(f"\nSaving {len(results_list)} results rows to {args.output}...")
        try:
            df_results = pd.DataFrame(results_list)
            column_order = ["Company Name", "Email", "Source URL", "Input URL", "Base Domain", "Status"]
            df_results = df_results.reindex(columns=column_order, fill_value="N/A")
            df_results.to_excel(args.output, index=False, engine='openpyxl')
            logging.info(f"Successfully saved data to {os.path.abspath(args.output)}")
        except ImportError:
            logging.error("`openpyxl` library not found. Please install it: pip install openpyxl")
            csv_output_file = args.output.replace('.xlsx', '.csv')
            try:
                df_results.to_csv(csv_output_file, index=False, encoding='utf-8-sig')
                logging.info(f"Successfully saved data as CSV (fallback): {os.path.abspath(csv_output_file)}")
            except Exception as csv_e:
                logging.error(f"Could not save as CSV either: {csv_e}")
        except Exception as e:
            logging.error(f"Error saving Excel file '{args.output}': {e}")
            csv_output_file = args.output.replace('.xlsx', '.csv')
            try:
                df_results.to_csv(csv_output_file, index=False, encoding='utf-8-sig')
                logging.info(f"Saved data as CSV fallback due to Excel error: {os.path.abspath(csv_output_file)}")
            except Exception as csv_e:
                logging.error(f"Could not save as CSV either: {csv_e}")
    else:
        logging.warning("No results were generated to save.")

    logging.info("Processing finished.")


if __name__ == "__main__":
    main()