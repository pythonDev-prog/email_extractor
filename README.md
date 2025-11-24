# Email Extractor

This project is a Python-based tool designed to extract email addresses from company websites. It takes a list of company URLs from an Excel file, crawls the websites, and identifies email addresses using various methods including `mailto` links, regex pattern matching, and Cloudflare email decoding.

## Features

- **Excel Input/Output**: Reads company names and URLs from an Excel file and saves the results to a new Excel file.
- **Web Crawling**: Crawls company websites to a specified depth to find contact pages.
- **Email Extraction**:
  - Extracts emails from `mailto:` links.
  - Uses Regex to find emails in plain text.
  - Decodes Cloudflare-protected emails.
- **Robustness**: Handles timeouts, retries, and various HTTP errors.
- **Logging**: Detailed logging of the extraction process.

## Prerequisites

- Python 3.x
- `pip` (Python package installer)

## Installation

1. Clone the repository:
   ```bash
   git clone <repository_url>
   ```
2. Install the required dependencies:
# Email Extractor

This project is a Python-based tool designed to extract email addresses from company websites. It takes a list of company URLs from an Excel file, crawls the websites, and identifies email addresses using various methods including `mailto` links, regex pattern matching, and Cloudflare email decoding.

## Features

- **Excel Input/Output**: Reads company names and URLs from an Excel file and saves the results to a new Excel file.
- **Web Crawling**: Crawls company websites to a specified depth to find contact pages.
- **Email Extraction**:
  - Extracts emails from `mailto:` links.
  - Uses Regex to find emails in plain text.
  - Decodes Cloudflare-protected emails.
- **Robustness**: Handles timeouts, retries, and various HTTP errors.
- **Logging**: Detailed logging of the extraction process.

## Prerequisites

- Python 3.x
- `pip` (Python package installer)

## Installation

1. Clone the repository:
   ```bash
   git clone <repository_url>
   ```
2. Install the required dependencies:
   ```bash
   pip install requests beautifulsoup4 pandas openpyxl lxml
   ```

## Usage

### Extract Emails from URLs
1.  Prepare your input Excel file (e.g., `Companies_urls.xlsx`) with columns for "Company Name" and "url".
2.  Run the script:
    ```bash
    python emails_scraping_codes/email_from_urls.py <path_to_input_file> --output <path_to_output_file>
    ```
    Optional arguments:
    - `--depth`: Maximum crawl depth (default: 1).
    - `--company-col`: Column name for Company Name (default: "Company Name").
    - `--url-col`: Column name for URL (default: "url").

### Extract Emails from Company Names
1.  Prepare a text file with company names (one per line).
2.  Run the script:
    ```bash
    python emails_scraping_codes/email_from_names.py <path_to_input_file> --output <path_to_output_file>
    ```
    Optional arguments:
    - `--depth`: Maximum crawl depth (default: 1).

## Disclaimer

This tool is for educational and legitimate data processing purposes only. Please respect website `robots.txt` files and terms of service when using web scrapers.
