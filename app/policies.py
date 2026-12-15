"""Authoritative fictional location configuration; no invented policy answers."""
POLICIES = {
    'name': 'Juniper & Rye',
    'timezone': 'America/New_York',
    'booking_window': 'Reservations open 60 days in advance.',
    'seatings': 'Reservation seatings are 5 pm, 6:30 pm and 8 pm, New York time.',
    'party_size': 'Online reservations accommodate one to six guests.',
    'allergies': 'Accommodation requests are recorded, not guaranteed. Speak with restaurant staff about allergies.',
    'accessibility': 'Accommodation requests are recorded, not guaranteed. Speak with restaurant staff about accessibility.',
}
# Restaurant opening hours, address, dress code and parking are intentionally unknown.
def get_policy(topic):
    value = POLICIES.get(topic)
    return {'topic': topic, 'known': value is not None, 'value': value,
            'source': 'fictional-location-config-v1',
            'notice': None if value is not None else 'This information is not configured. Please contact restaurant staff.'}
