import requests

API_URL = "https://cloud.flowiseai.com/api/v1/prediction/351e26ba-d6f8-4e3b-a4aa-e741567fcdbd"

def classify_claim(claim_text, claim_id="", customer_city="", order_date=None):
    # Convert order_date to string for JSON serialization
    order_date_str = ""
    if order_date:
        if hasattr(order_date, 'strftime'):
            order_date_str = order_date.strftime('%Y-%m-%d')
        else:
            order_date_str = str(order_date)
    
    # Based on the API structure, it expects form inputs with specific names
    # The API doesn't allow both 'question' and 'form' at the same time
    payload = {
        "form": {
            "claimId": claim_id,
            "claimText": claim_text,
            "customerCity": customer_city,
            "orderDate": order_date_str
        }
    }
    
    # Also add the parameters at the root level for compatibility
    if claim_id:
        payload["claimId"] = claim_id
    if customer_city:
        payload["customerCity"] = customer_city
    if order_date_str:
        # Convert date to timestamp format that the API expects
        if hasattr(order_date, 'timestamp'):
            payload["orderDate"] = int(order_date.timestamp() * 1000)  # Convert to milliseconds
        else:
            payload["orderDate"] = order_date_str
    
    # Debug: print what we're sending
    print(f"API Payload: {payload}")
    
    response = requests.post(API_URL, json=payload)
    result = response.json()
    
    # Debug: print the full API response
    print(f"DEBUG - Full API Response: {result}")
    
    return result
