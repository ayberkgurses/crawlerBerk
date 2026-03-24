The site has 3 main pages:
1. Crawler
2. Crawler status
3. Search
The Crawler page allows users to create crawler jobs with a given origin URL and depth, along
with other optional parameters and limits defined in the API section. When the user clicks the
crawl button, a new thread is created to start crawling the initial page at the specified depth,
performing the crawler operation as defined below. After creating a crawler, users can see its
status, whether it's still running or finished. During or after completion, a small link will direct
users to the crawler's current status based on its ID. Additionally, the crawler page will display
the status of previous crawler operations below, ordered by time, with links to view the results of
each operation.
The Crawler status page allows users to view the current status of each crawler operation. It
uses long polling to display state logs and provide key insights. If the operation is completed or
interrupted, it will be noted at the top of the page.
The Search page allows users to search with a query. The query will be parsed into text, and
results will be returned based on the maximum hits from the filesystem, showing the URL, origin
URL, and depth relevant to the search.