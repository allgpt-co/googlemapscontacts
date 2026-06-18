"""
Configuration module for the US Healthcare Facility Discovery Platform.
"""

import os

# =============================================================================
# API Keys
# =============================================================================
# Direct key to completely bypass system environment variable overrides
SERPER_API_KEY = "2500ca8c9c7defd324c5d9d3dcd4db1009ed7e9c"

# =============================================================================
# Database
# =============================================================================
DATABASE_PATH = "healthcare_providers.db"

# =============================================================================
# Serper API
# =============================================================================
SERPER_BASE_URL = "https://google.serper.dev"

# =============================================================================
# Rate Limiting
# =============================================================================
SERPER_DELAY = 1.0       # seconds between Serper API calls
CRAWL_DELAY = 2.0        # seconds between website crawl requests
MAX_RETRIES = 3           # max retry attempts for failed requests

# =============================================================================
# CMS Datasets
# =============================================================================
CMS_DATASETS = {
    "hospitals": "https://data.cms.gov/provider-data/api/1/datastore/query/xubh-q36u/0?limit=10000&offset=0",
    # Note: real CMS API endpoints, we'll paginate
}

# =============================================================================
# NPPES API
# =============================================================================
NPPES_API_URL = "https://npiregistry.cms.hhs.gov/api/?version=2.1"

# =============================================================================
# US States (50 states + DC)
# =============================================================================
US_STATES = [
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL",
    "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME",
    "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH",
    "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI",
    "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI",
    "WY",
]

# =============================================================================
# Healthcare Categories for Search Queries
# =============================================================================
HEALTHCARE_CATEGORIES = [
    "hospital",
    "medical clinic",
    "urgent care",
    "family practice",
    "internal medicine",
    "cardiology clinic",
    "oncology center",
    "radiology center",
    "surgery center",
    "dialysis center",
    "rehab facility",
    "dental clinic",
    "behavioral health clinic",
    "pediatric clinic",
    "orthopedic clinic",
    "dermatology clinic",
    "ob gyn clinic",
    "eye clinic ophthalmology",
    "physical therapy",
    "chiropractic",
]

# =============================================================================
# Major Cities by State (top 3-5 per state)
# =============================================================================
MAJOR_CITIES = {
    "AL": ["Birmingham", "Montgomery", "Huntsville", "Mobile", "Tuscaloosa"],
    "AK": ["Anchorage", "Fairbanks", "Juneau"],
    "AZ": ["Phoenix", "Tucson", "Mesa", "Chandler", "Scottsdale"],
    "AR": ["Little Rock", "Fort Smith", "Fayetteville", "Springdale", "Jonesboro"],
    "CA": ["Los Angeles", "San Francisco", "San Diego", "San Jose", "Sacramento"],
    "CO": ["Denver", "Colorado Springs", "Aurora", "Fort Collins", "Lakewood"],
    "CT": ["Bridgeport", "New Haven", "Hartford", "Stamford", "Waterbury"],
    "DE": ["Wilmington", "Dover", "Newark"],
    "DC": ["Washington"],
    "FL": ["Jacksonville", "Miami", "Tampa", "Orlando", "St. Petersburg"],
    "GA": ["Atlanta", "Augusta", "Columbus", "Savannah", "Athens"],
    "HI": ["Honolulu", "Pearl City", "Hilo"],
    "ID": ["Boise", "Meridian", "Nampa", "Idaho Falls", "Pocatello"],
    "IL": ["Chicago", "Aurora", "Rockford", "Joliet", "Naperville"],
    "IN": ["Indianapolis", "Fort Wayne", "Evansville", "South Bend", "Carmel"],
    "IA": ["Des Moines", "Cedar Rapids", "Davenport", "Sioux City", "Iowa City"],
    "KS": ["Wichita", "Overland Park", "Kansas City", "Olathe", "Topeka"],
    "KY": ["Louisville", "Lexington", "Bowling Green", "Owensboro", "Covington"],
    "LA": ["New Orleans", "Baton Rouge", "Shreveport", "Lafayette", "Lake Charles"],
    "ME": ["Portland", "Lewiston", "Bangor"],
    "MD": ["Baltimore", "Columbia", "Germantown", "Silver Spring", "Waldorf"],
    "MA": ["Boston", "Worcester", "Springfield", "Cambridge", "Lowell"],
    "MI": ["Detroit", "Grand Rapids", "Warren", "Sterling Heights", "Ann Arbor"],
    "MN": ["Minneapolis", "St. Paul", "Rochester", "Duluth", "Bloomington"],
    "MS": ["Jackson", "Gulfport", "Southaven", "Hattiesburg", "Biloxi"],
    "MO": ["Kansas City", "St. Louis", "Springfield", "Columbia", "Independence"],
    "MT": ["Billings", "Missoula", "Great Falls"],
    "NE": ["Omaha", "Lincoln", "Bellevue", "Grand Island", "Kearney"],
    "NV": ["Las Vegas", "Henderson", "Reno", "North Las Vegas", "Sparks"],
    "NH": ["Manchester", "Nashua", "Concord"],
    "NJ": ["Newark", "Jersey City", "Paterson", "Elizabeth", "Edison"],
    "NM": ["Albuquerque", "Las Cruces", "Rio Rancho", "Santa Fe", "Roswell"],
    "NY": ["New York", "Buffalo", "Rochester", "Yonkers", "Syracuse"],
    "NC": ["Charlotte", "Raleigh", "Greensboro", "Durham", "Winston-Salem"],
    "ND": ["Fargo", "Bismarck", "Grand Forks"],
    "OH": ["Columbus", "Cleveland", "Cincinnati", "Toledo", "Akron"],
    "OK": ["Oklahoma City", "Tulsa", "Norman", "Broken Arrow", "Edmond"],
    "OR": ["Portland", "Salem", "Eugene", "Gresham", "Hillsboro"],
    "PA": ["Philadelphia", "Pittsburgh", "Allentown", "Reading", "Erie"],
    "RI": ["Providence", "Warwick", "Cranston"],
    "SC": ["Charleston", "Columbia", "North Charleston", "Mount Pleasant", "Greenville"],
    "SD": ["Sioux Falls", "Rapid City", "Aberdeen"],
    "TN": ["Nashville", "Memphis", "Knoxville", "Chattanooga", "Clarksville"],
    "TX": ["Houston", "San Antonio", "Dallas", "Austin", "Fort Worth"],
    "UT": ["Salt Lake City", "West Valley City", "Provo", "West Jordan", "Orem"],
    "VT": ["Burlington", "South Burlington", "Rutland"],
    "VA": ["Virginia Beach", "Norfolk", "Chesapeake", "Richmond", "Arlington"],
    "WA": ["Seattle", "Spokane", "Tacoma", "Vancouver", "Bellevue"],
    "WV": ["Charleston", "Huntington", "Morgantown"],
    "WI": ["Milwaukee", "Madison", "Green Bay", "Kenosha", "Racine"],
    "WY": ["Cheyenne", "Casper", "Laramie"],
}

# =============================================================================
# Crawl Configuration
# =============================================================================
CRAWL_MAX_DEPTH = 2
CRAWL_TIMEOUT = 30
CRAWL_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
