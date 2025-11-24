import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup
import re
import time
from urllib.parse import urlparse, urljoin
import pandas as pd
from googlesearch import search
import logging
import random
import os
import argparse
import sys

# --- Configuration ---
CONNECT_TIMEOUT = 15
READ_TIMEOUT = 25
MIN_REQUEST_DELAY = 2.0
MAX_REQUEST_DELAY = 4.5
MIN_SEARCH_DELAY = 3.0
MAX_SEARCH_DELAY = 7.0

SEARCH_QUERY_TEMPLATE = "{} official website contact OR about OR email OR home"
NUM_SEARCH_RESULTS = 5

EMAIL_REGEX = r"mailto:([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})|([a-zA-Z0-9._%+-]+@[a-zA-0-9.-]+\.[a-zA-Z]{2,})"
SIMPLE_EMAIL_VALIDATION_REGEX = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"

CONTACT_KEYWORDS = [
    'contact', 'about', 'team', 'legal', 'privacy', 'support', 'imprint',
    'impressum', 'enquire', 'inquire', 'career', 'press', 'media'
]

EXCLUDED_DOMAINS = [
    'linkedin.com', 'facebook.com', 'twitter.com', 'instagram.com',
    'youtube.com', 'crunchbase.com', 'bloomberg.com', 'reuters.com',
    'owler.com', 'zoominfo.com', 'apollo.io', 'signalhire.com',
    'zaubacorp.com', 'indiankanoon.org', 'wikipedia.org',
    'glassdoor.com', 'indeed.com', 'google.com', 'maps.google.com',
    'pinterest.com', 'github.com', 'medium.com', 'tiktok.com',
    'angel.co', 'app.dealroom.co', 'pitchbook.com'
]

USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:124.0) Gecko/20100101 Firefox/124.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 Edg/123.0.0.0',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15',
]


def get_default_headers():
    """
    Returns a dictionary of default HTTP headers for web requests.
    """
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
    """
    Configures the logging system to output INFO level messages and above
    to the console.
    """
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


def get_random_user_agent():
    """
    Selects and returns a random user agent string from the predefined list.

    Returns:
        str: A randomly selected user agent string.
    """
    return random.choice(USER_AGENTS)


def create_session():
    """
    Creates a requests.Session object configured with retry logic for robustness
    against transient network issues or server errors.

    Returns:
        requests.Session: A configured requests session.
    """
    session = requests.Session()
    retries = Retry(total=3, backoff_factor=0.5, status_forcelist=[500, 502, 503, 504])
    adapter = HTTPAdapter(max_retries=retries)
    session.mount('http://', adapter)
    session.mount('https://', adapter)
    return session


def read_company_names(filepath):
    """
    Reads company names from a specified text file. Each non-empty, non-commented
    line is treated as a company name.

    Args:
        filepath (str): The path to the input text file.

    Returns:
        list: A list of company names. Returns None if the file cannot be read.
    """
    names = []
    try:
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                names = [line.strip() for line in f if line.strip() and not line.startswith('#')]
        except UnicodeDecodeError:
            logging.warning(f"UTF-8 decoding failed for {filepath}. Trying latin-1.")
            with open(filepath, 'r', encoding='latin-1') as f:
                names = [line.strip() for line in f if line.strip() and not line.startswith('#')]
        logging.info(f"Read {len(names)} company names from {filepath}")
    except FileNotFoundError:
        logging.error(f"Error: Input file '{filepath}' not found.")
        return None
    except Exception as e:
        logging.error(f"Error reading {filepath}: {e}")
        return None
    return names


def find_potential_websites(company_name):
    """
    Searches Google for potential official websites for a given company name.

    Args:
        company_name (str): The name of the company to search for.

    Returns:
        list: A list of URLs found in the Google search results.
    """
    query = SEARCH_QUERY_TEMPLATE.format(company_name)
    logging.info(f"Searching Google for: '{query}'")
    try:
        delay = random.uniform(MIN_SEARCH_DELAY, MAX_SEARCH_DELAY)
        logging.debug(f"Waiting {delay:.2f}s before Google search...")
        time.sleep(delay)
        results = list(search(query, num_results=NUM_SEARCH_RESULTS, lang="en", sleep_interval=2))
        if results:
            logging.info(f"Found {len(results)} potential URLs via Google: {results}")
            return results
        else:
            logging.warning(f"No Google search results found for '{company_name}'.")
            return []
    except Exception as e:
        logging.error(f"Error during Google search for '{company_name}': {e}")
        if "429" in str(e) or "Too Many Requests" in str(e):
            logging.error("Google search likely blocked (HTTP 429). Increase delays (MIN/MAX_SEARCH_DELAY), reduce NUM_SEARCH_RESULTS, or consider using proxies/APIs.")
            time.sleep(30)
        return []


def select_best_website(company_name, search_results):
    """
    Selects the most likely official website from a list of search results,
    prioritizing results whose domains are not in EXCLUDED_DOMAINS.

    Args:
        company_name (str): The name of the company.
        search_results (list): A list of URLs obtained from a search engine.

    Returns:
        str or None: The URL of the selected best website, or None if no suitable
                     website is found.
    """
    if not search_results:
        return None

    logging.debug(f"Selecting best website for '{company_name}' from: {search_results}")

    for url in search_results:
        try:
            parsed_url = urlparse(url)
            domain = parsed_url.netloc.lower()
            if domain.startswith('www.'):
                domain = domain[4:]

            is_excluded = False
            for excluded in EXCLUDED_DOMAINS:
                if domain == excluded or domain.endswith('.' + excluded):
                    is_excluded = True
                    logging.debug(f"'{url}' (domain: {domain}) is excluded.")
                    break

            if not is_excluded:
                logging.info(f"Selected '{url}' as potential official website (domain not excluded).")
                return url

        except Exception as e:
            logging.warning(f"Error parsing URL '{url}' during selection: {e}")
            continue

    logging.warning(f"All search results for '{company_name}' seemed to be excluded domains. Falling back to the first result: {search_results[0]}")
    return search_results[0]


def get_page_content(session, url, referer=None):
    """
    Fetches the content of a given URL using a requests session and parses it
    with BeautifulSoup. Handles various HTTP errors, timeouts, and large pages.

    Args:
        session (requests.Session): The requests session to use for the GET request.
        url (str): The URL of the page to fetch.
        referer (str, optional): The referer URL to include in the request headers. Defaults to None.

    Returns:
        tuple: A tuple containing:
            - BeautifulSoup object: The parsed HTML content of the page, or None on error.
            - str: The final URL after any redirects, or the original URL on error.
    """
    headers = get_default_headers()
    headers['User-Agent'] = get_random_user_agent()
    if referer and urlparse(referer).scheme in ['http', 'https']:
        headers['Referer'] = referer
        headers['Sec-Fetch-Site'] = 'same-origin' if urlparse(url).netloc == urlparse(referer).netloc else 'cross-site'
    else:
        headers['Sec-Fetch-Site'] = 'none'

    logging.debug(f"Requesting {url} with Referer: {headers.get('Referer', 'None')}, Sec-Fetch-Site: {headers.get('Sec-Fetch-Site')}")
    try:
        response = session.get(url, headers=headers, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), allow_redirects=True)
        response.raise_for_status()

        content_type = response.headers.get('content-type', '').lower()
        if 'html' not in content_type:
            logging.warning(f"Skipping non-HTML content at {response.url} (Content-Type: {content_type})")
            return None, response.url

        response.encoding = response.apparent_encoding
        content = response.text
        if len(content) > 7_000_000:
            logging.warning(f"Skipping excessively large page (>7MB) at {response.url}")
            return None, response.url

        soup = BeautifulSoup(content, 'lxml')
        logging.debug(f"Successfully fetched and parsed {response.url} (Final URL)")
        return soup, response.url
    except requests.exceptions.Timeout:
        logging.error(f"Timeout error fetching {url}")
        return None, url
    except requests.exceptions.HTTPError as e:
        logging.error(f"HTTP {e.response.status_code} error fetching {url}")
        if e.response.status_code == 403:
            logging.error(f"Access Denied (403 Forbidden) for {url}. The site may be blocking scrapers.")
        return None, e.response.url if e.response else url
    except requests.exceptions.RequestException as e:
        logging.error(f"Request error fetching {url}: {e}")
        return None, url
    except Exception as e:
        logging.error(f"Unexpected error processing content from {url}: {e}")
        return None, url


def decode_cf_email(encoded_string):
    """
    Decodes Cloudflare-protected email addresses.

    Args:
        encoded_string (str): The encoded email string found in HTML.

    Returns:
        str or None: The decoded email address, or None if decoding fails.
    """
    try:
        r = int(encoded_string[:2], 16)
        email = ''.join([chr(int(encoded_string[i:i+2], 16) ^ r) for i in range(2, len(encoded_string), 2)])
        return email
    except (ValueError, TypeError, IndexError) as e:
        logging.warning(f"Could not decode Cloudflare email string '{encoded_string[:20]}...': {e}")
        return None


def extract_emails_from_soup(soup, source_url):
    """
    Extracts email addresses from a BeautifulSoup object using various methods:
    mailto links, Cloudflare-protected emails, and regex matching in plain text.

    Args:
        soup (BeautifulSoup): The parsed HTML content of a page.
        source_url (str): The URL from which the soup was generated, used for logging.

    Returns:
        set: A set of unique, validated email addresses found on the page.
    """
    emails_found = set()
    if not soup:
        return emails_found

    common_filters = [
        '.png', '.jpg', '.jpeg', '.gif', '.webp', '.css', '.js', '.svg',
        '.woff', '.ttf', '.pdf', '.doc', '.docx', '.zip', '@example.',
        '@domain.', '@yourdomain.', 'sentry.io', 'wixpress.', '.wix.com',
        'example.com', 'email.com', 'email.net', 'domain.com',
        'localhost', 'example.org', 'test.com', 'test.org', 'test.net',
        'email@...',
    ]

    # 1. Find mailto: links
    for a_tag in soup.find_all('a', href=True):
        href = a_tag.get('href', '')
        if isinstance(href, str) and href.lower().startswith('mailto:'):
            potential_email = href[7:].split('?')[0].strip().lower()
            if potential_email and re.fullmatch(SIMPLE_EMAIL_VALIDATION_REGEX, potential_email):
                if not any(filt in potential_email for filt in common_filters):
                    emails_found.add(potential_email)
                    logging.debug(f"Found mailto email: {potential_email} on {source_url}")

    # 2. Find and decode Cloudflare emails (span tags)
    for span in soup.find_all('span', class_='__cf_email__', attrs={'data-cfemail': True}):
        encoded_str = span.get('data-cfemail')
        if encoded_str:
            decoded_email = decode_cf_email(encoded_str)
            if decoded_email:
                decoded_email = decoded_email.lower()
                if re.fullmatch(SIMPLE_EMAIL_VALIDATION_REGEX, decoded_email):
                    if not any(filt in decoded_email for filt in common_filters):
                        if decoded_email not in emails_found:
                            logging.debug(f"Found Cloudflare email (decoded): {decoded_email} on {source_url}")
                        emails_found.add(decoded_email)

    # 3. Find and decode Cloudflare emails (in href attributes)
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
                                if decoded_email not in emails_found:
                                    logging.debug(f"Found Cloudflare email in href (decoded): {decoded_email} on {source_url}")
                                emails_found.add(decoded_email)
            except Exception as e:
                logging.warning(f"Error decoding Cloudflare href '{href}' on {source_url}: {e}")


    # 4. Find emails in plain text using regex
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
                        if email not in emails_found:
                            logging.debug(f"Found text email: {email} on {source_url}")
                        emails_found.add(email)
    except Exception as e:
        logging.error(f"Error extracting text or running regex on {source_url}: {e}")

    return emails_found


def crawl_site_for_emails(session, start_url, base_domain, max_depth):
    """
    Recursively crawls a website up to a specified depth to find email addresses.
    It prioritizes links containing contact-related keywords.

    Args:
        session (requests.Session): The requests session to use for fetching pages.
        start_url (str): The initial URL to start crawling from.
        base_domain (str): The base domain of the website to restrict crawling within.
        max_depth (int): The maximum depth to crawl from the start_url (0 for homepage only).

    Returns:
        dict: A dictionary where keys are found email addresses and values are
              the URLs where they were found.
    """
    found_emails_with_sources = {}
    urls_to_visit_queue = [(start_url, 0, None)]  # (url, depth, referer_url)
    visited_urls = set()

    while urls_to_visit_queue:
        current_url, current_depth, referer_url = urls_to_visit_queue.pop(0)

        parsed_current = urlparse(current_url)
        url_key = urljoin(current_url, parsed_current.path)
        if parsed_current.query:
            url_key += '?' + parsed_current.query

        if url_key in visited_urls or current_depth > max_depth:
            continue

        logging.info(f"Crawling (Depth {current_depth}/{max_depth}): {current_url} (Referer: {referer_url})")
        visited_urls.add(url_key)

        delay = random.uniform(MIN_REQUEST_DELAY, MAX_REQUEST_DELAY)
        logging.debug(f"Waiting {delay:.2f}s before fetching {current_url}...")
        time.sleep(delay)

        soup, final_url = get_page_content(session, current_url, referer=referer_url)
        actual_source_url = final_url or current_url

        if soup:
            page_emails = extract_emails_from_soup(soup, actual_source_url)
            if page_emails:
                logging.info(f"Found {len(page_emails)} email(s) on {actual_source_url}: {', '.join(sorted(list(page_emails)))}")
                for email in page_emails:
                    if email not in found_emails_with_sources:
                        found_emails_with_sources[email] = actual_source_url

            if current_depth < max_depth:
                links_added_for_next_depth = 0
                current_page_domain = urlparse(actual_source_url).netloc

                if current_page_domain == base_domain:
                    for link in soup.find_all('a', href=True):
                        href = link.get('href', '').strip()
                        if not href or href.startswith('#') or href.lower().startswith(('mailto:', 'tel:', 'javascript:')):
                            continue

                        abs_url = urljoin(actual_source_url, href)
                        parsed_link = urlparse(abs_url)

                        next_url_key = urljoin(abs_url, parsed_link.path)
                        if parsed_link.query:
                            next_url_key += '?' + parsed_link.query

                        if (parsed_link.scheme in ['http', 'https'] and
                            parsed_link.netloc == base_domain and
                            not any(parsed_link.path.lower().endswith(ext) for ext in ['.pdf', '.jpg', '.png', '.zip', '.docx', '.gif', '.webp', '.xml', '.css', '.js', '.svg', '.woff', '.ttf', '.exe', '.dmg', '.mp4', '.mp3', '.avi']) and
                            next_url_key not in visited_urls and
                            not any(urljoin(u, urlparse(u).path + (('?' + urlparse(u).query) if urlparse(u).query else '')) == next_url_key for u, d, r in urls_to_visit_queue)):

                            link_text = link.get_text(strip=True).lower()
                            path_lower = parsed_link.path.lower()
                            query_lower = parsed_link.query.lower()

                            is_relevant = any(keyword in path_lower or keyword in query_lower or keyword in link_text for keyword in CONTACT_KEYWORDS)

                            if is_relevant:
                                urls_to_visit_queue.append((abs_url, current_depth + 1, actual_source_url))
                                links_added_for_next_depth += 1
                                # logging.debug(f"Adding relevant link to queue: {abs_url}")

                    if links_added_for_next_depth > 0:
                        logging.debug(f"Added {links_added_for_next_depth} relevant links from {actual_source_url} for next depth.")
                else:
                    logging.warning(f"Redirected or landed on page {actual_source_url} which is outside the base domain {base_domain}. Not following links from here.")
        else:
            logging.warning(f"Failed to get content for {current_url}, cannot process for emails or links.")

    return found_emails_with_sources


def main():
    """
    Main execution function for the email extraction script.
    Parses command-line arguments, reads company names, searches for websites,
    crawls them for emails, and saves the results to an Excel file.
    """
    setup_logging()

    parser = argparse.ArgumentParser(
        description="Find company websites and extract emails by crawling. "
                    "Requires an input text file with company names, one per line."
    )
    parser.add_argument(
        "input_file",
        help="Path to the text file containing company names (one per line). "
             "Lines starting with '#' are ignored."
    )
    parser.add_argument(
        "--output",
        default="company_emails_found.xlsx",
        help="Path to the output Excel file where results will be saved. "
             "Defaults to 'company_emails_found.xlsx'."
    )
    parser.add_argument(
        "--depth",
        type=int,
        default=1,
        help="Maximum crawl depth for each company's website. "
             "0 for homepage only, 1 for homepage + directly linked pages, etc. "
             "Defaults to 1."
    )

    args = parser.parse_args()

    company_names = read_company_names(args.input_file)
    if not company_names:
        logging.error("No company names found in the input file or file not accessible. Exiting.")
        sys.exit(1)

    results_list = []
    logging.info(f"Starting email extraction process for {len(company_names)} companies...")

    for i, company in enumerate(company_names):
        logging.info(f"\n--- Processing Company {i+1}/{len(company_names)}: {company} ---")

        selected_website_url = None
        base_domain = None
        found_emails_dict = {}
        process_status = "Search Started"
        session = create_session()

        try:
            potential_websites = find_potential_websites(company)

            if potential_websites:
                process_status = "Website Selection"
                selected_website_url = select_best_website(company, potential_websites)

                if selected_website_url:
                    try:
                        # Ensure URL has a scheme for urlparse
                        start_url = selected_website_url
                        if not start_url.startswith(('http://', 'https://')):
                            start_url = f"https://{start_url}"

                        parsed_uri = urlparse(start_url)
                        if parsed_uri.scheme and parsed_uri.netloc:
                            base_domain = parsed_uri.netloc
                            logging.info(f"Selected Website for Crawling: {start_url} (Base Domain: {base_domain})")
                            process_status = "Crawling Started"

                            found_emails_dict = crawl_site_for_emails(session, start_url, base_domain, args.depth)
                            process_status = "Crawling Finished"

                        else:
                            logging.error(f"Could not parse a valid base domain from selected URL: {selected_website_url}. Skipping crawl.")
                            process_status = "Invalid URL Selected"
                            selected_website_url = f"Invalid ({selected_website_url})"

                    except Exception as parse_err:
                        logging.error(f"Error parsing or normalizing selected URL '{selected_website_url}' for {company}: {parse_err}")
                        process_status = "URL Processing Error"
                        selected_website_url = f"Error ({selected_website_url})"
                else:
                    logging.error(f"Website selection failed unexpectedly for {company}.")
                    process_status = "Website Selection Failed"

            else:
                logging.warning(f"Could not find any potential websites for {company} via search.")
                process_status = "Website Not Found (Search)"

        except Exception as e:
            logging.error(f"Critical error during processing for {company} (URL: {selected_website_url}): {e}", exc_info=True)
            process_status = f"Processing Error ({type(e).__name__})"

        finally:
            session.close()

        if found_emails_dict:
            logging.info(f"SUCCESS: Found {len(found_emails_dict)} emails for {company}.")
            for email, source in found_emails_dict.items():
                results_list.append({
                    "Company Name": company,
                    "Email": email,
                    "Source": source,
                    "Website": selected_website_url or "N/A",
                    "Status": "Email Found"
                })
        else:
            logging.warning(f"INFO: No emails found for {company}. Final Status: {process_status}")
            results_list.append({
                "Company Name": company,
                "Email": "Not Found",
                "Source": "N/A",
                "Website": selected_website_url or process_status,
                "Status": process_status
            })

    if results_list:
        logging.info(f"\nSaving {len(results_list)} results rows to {args.output}...")
        try:
            df = pd.DataFrame(results_list)
            column_order = ["Company Name", "Email", "Source", "Website", "Status"]
            df = df.reindex(columns=column_order, fill_value="N/A")

            df.to_excel(args.output, index=False, engine='openpyxl')
            logging.info(f"Successfully saved data to {os.path.abspath(args.output)}")
        except ImportError:
            logging.error("`openpyxl` library not found. Please install it: pip install openpyxl")
            logging.info("Attempting to save as CSV instead.")
            csv_output_file = args.output.replace('.xlsx', '.csv')
            try:
                df.to_csv(csv_output_file, index=False, encoding='utf-8-sig')
                logging.info(f"Successfully saved data as CSV (fallback): {os.path.abspath(csv_output_file)}")
            except Exception as csv_e:
                logging.error(f"Could not save as CSV either: {csv_e}")
        except Exception as e:
            logging.error(f"Error saving Excel file '{args.output}': {e}")
            try:
                csv_output_file = args.output.replace('.xlsx', '.csv')
                df.to_csv(csv_output_file, index=False, encoding='utf-8-sig')
                logging.info(f"Saved data as CSV fallback due to Excel error: {os.path.abspath(csv_output_file)}")
            except Exception as csv_e:
                logging.error(f"Could not save as CSV either: {csv_e}")
    else:
        logging.warning("No results were generated to save.")

    logging.info("Processing finished.")


if __name__ == "__main__":
    main()
