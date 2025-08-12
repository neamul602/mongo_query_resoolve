import pymongo
from bson import ObjectId
import traceback

# CONFIG
MONGO_URI = "mongodb://localhost:27017"
DB_NAME = "BusNetwork"
COMPANY_COLLECTION = "enlisted_companies"
AFFILIATION_COLLECTION = "company_affiliations"


def get_db():
    client = pymongo.MongoClient(MONGO_URI)
    return client[DB_NAME]

def lambda_handler(event, context=None):
    print("event:", event)
    try:
        query_params = event.get("queryStringParameters", {})
        required_fields = ['requester_company_id']
        missing_fields = [field for field in required_fields if field not in query_params]

        if missing_fields:
            return {
                "statusCode": 400,
                "body": f"Missing required fields: {', '.join(missing_fields)}"
            }

        requester_company_id = ObjectId(query_params['requester_company_id'])
        search = query_params.get('search', None)
        limit = int(query_params.get('limit', 10))
        skip = int(query_params.get('skip', 0))
        sort_field = query_params.get('sort_field', 'name')
        sort_order = query_params.get('sort_order', 'asc')

        db = get_db()

        # Sorting mapping
        sort_field_map = {
            "name": "available_companies.name",
            "org_number": "available_companies.org_number",
            "_id": "available_companies._id"
        }
        sort_field_db = sort_field_map.get(sort_field.lower(), "available_companies.name")
        sort_order_db = pymongo.ASCENDING if sort_order.lower() == 'asc' else pymongo.DESCENDING

        #  Aggregation Pipeline 
        pipeline = [
            {"$match": {"_id": requester_company_id}},

            # Lookup same-country companies
            {
                "$lookup": {
                    "from": COMPANY_COLLECTION,
                    "let": {"country": "$country_code"},
                    "pipeline": [
                        {"$match": {"$expr": {"$eq": ["$country_code", "$$country"]}}}
                    ],
                    "as": "same_country_companies"
                }
            },

            # Lookup affiliations for exclusion
            {
                "$lookup": {
                    "from": AFFILIATION_COLLECTION,
                    "localField": "_id",
                    "foreignField": "host_company.id",
                    "as": "affiliations"
                }
            },

            # Collect excluded IDs
            {
                "$addFields": {
                    "excluded_ids": {
                        "$map": {
                            "input": "$affiliations",
                            "as": "a",
                            "in": "$$a.target_company.id"
                        }
                    }
                }
            },

            # Filter to available companies
            {
                "$addFields": {
                    "available_companies": {
                        "$filter": {
                            "input": "$same_country_companies",
                            "as": "comp",
                            "cond": {
                                "$and": [
                                    {"$ne": ["$$comp._id", "$_id"]},
                                    {"$not": {"$in": ["$$comp._id", "$excluded_ids"]}}
                                ]
                            }
                        }
                    }
                }
            },

            # Project only available companies
            {"$project": {"available_companies": 1, "_id": 0}},

            # Unwind so we can sort & paginate
            {"$unwind": "$available_companies"},

            {"$sort": {sort_field_db: sort_order_db}},
            {"$skip": skip},
            {"$limit": limit}
        ]

        result = list(db[COMPANY_COLLECTION].aggregate(pipeline))

        # Flatten result for response
        companies = [doc["available_companies"] for doc in result]

        return {
            "statusCode": 200,
            "body": {
                "count": len(companies),
                "result": companies
            }
        }

    except Exception as e:
        traceback.print_exc()
        return {
            "statusCode": 500,
            "body": f"Error: {str(e)}"
        }


if __name__ == "__main__":

    event = {
        "queryStringParameters": {
            "requester_company_id": "65e95715953eb2296ad8da06",
            "search": "",
            "limit": "10",
            "skip": "0",
            "sort_field": "name",
            "sort_order": "asc"
        }
    }
    response = lambda_handler(event)
    print(response)
