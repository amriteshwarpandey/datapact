# Decisions

## Access tokens are checked against the pact every time

A signed token that is valid on its own would save a query. It would also keep working for minutes after a person ended the pact. That breaks the one promise this project makes, so the query stays.

## Roles, rules and consent are three separate things

Roles say what staff may do in the admin pages. Rules describe situations in which data is never given. Consent gives access. Only consent can, and no role or rule can replace it.

## One activity chain per person

A single chain for everybody would make every request wait for the same lock. With a chain per person, requests about different people do not wait for each other, and a person can check their own record without seeing others.

## Refresh tokens are replaced at each use

If an old refresh token is used again, somebody has a copy. All tokens of that pact stop working then, and the app has to ask again.
