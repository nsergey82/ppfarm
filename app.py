import os

from flask import Flask, request, json
from flask_cors import CORS
from gql import Client, gql
from gql.transport.aiohttp import AIOHTTPTransport

app = Flask(__name__, static_folder="", static_url_path="")
CORS(app)

PP_SECRET_TOKEN = os.getenv("FARM_JWT_SECRET", "secret")
print(PP_SECRET_TOKEN[0:5])

PUBLIC_PROVISIONER_URL = os.getenv(
    "PUBLIC_PROVISIONER_URL", "http://64.227.64.55:4000/graphql"
)


@app.route("/")
def index():
    return app.send_static_file("horticultural.html")


def _start_client(ename):
    transport = AIOHTTPTransport(
        url=PUBLIC_PROVISIONER_URL,  # strictly we should ask the registry for ename's ip
        headers={"X-ENAME": ename, "Authorization": f"Bearer {PP_SECRET_TOKEN}"},
    )
    return Client(transport=transport)


def _get_state_mid(client):
    query = gql(
        """
        query { 
            findMetaEnvelopesByOntology(ontology: "FarmingState"){
                id
            }
        }
    """
    )
    result = client.execute(query)
    mes = result["findMetaEnvelopesByOntology"]
    if len(mes):
        return mes[0]["id"]
    return None


def _get_state_id_and_value(client, mid):
    query = gql(
        f"""
      query {{
        getMetaEnvelopeById(id: "{mid}") {{
          id
          ontology
          parsed
          envelopes {{
            id
            ontology
            value
            valueType
          }}
        }}
      }}
      """
    )
    result = client.execute(query)["getMetaEnvelopeById"]["envelopes"]
    data = {}
    for i, envelope in enumerate(result):
        app.logger.debug(f"{i}, {mid}, {envelope}")
        data[envelope["ontology"]] = envelope["value"]

    return (result[0]["id"], data)


def _store_state_value(client, state):
    mutation = gql(
        f"""
            mutation MyMutation1 {{
            storeMetaEnvelope(input: {{
                ontology: "FarmingState",
                payload: {{
                  state: {{ field: "{state['field']}", collected: {state['collected']} }}
                }},
                acl: ["*"]}}) {{
                metaEnvelope {{
                id
                ontology
                parsed
                }}
                envelopes {{
                id
                ontology
                value
                valueType
                }}
            }}
            }}
        """
    )
    return client.execute(mutation)


def _update_state_value(client, state_id, state):
    mutation = gql(
        f"""
        mutation MyMutation2 {{
          updateMetaEnvelopeById(
            id: "{state_id}",
            input: {{
              payload: {{ field: "{state['field']}", collected: {state['collected']} }}
              ontology: "FarmingState"
              acl: ["*"]
            }}
          ) {{
            metaEnvelope {{
              id
              ontology
              parsed
            }}
            envelopes {{
              id
              ontology
              value
              valueType
            }}
          }}
        }}
        """
    )
    return client.execute(mutation)


def _delete_one_state(client):
    mid = _get_state_mid(client)
    if mid is None:
        app.logger.info("No more states to delete")
        return False
    mutation = gql(
        f"""
        mutation {{
            deleteMetaEnvelope(id: "{mid}")
        }}
        """
    )
    rc = client.execute(mutation)
    if len(rc.get("errors", [])):
        app.logger.warning(f"Error deleting: {rc.errors}")
    return True


@app.route("/delete/<ename>")
def delete(ename: str):
    client = _start_client(ename)
    _delete_one_state(client)
    return "OK", 200


@app.route("/save", methods=["POST", "OPTIONS"])
def save():
    data = request.get_json()
    ename = data["ename"]
    gamestate = data["gamestate"]
    app.logger.info(f"{ename}, saving state: {gamestate}")
    client = _start_client(ename)
    mid = _get_state_mid(client)
    if mid is not None:
        rc = _update_state_value(client, mid, gamestate)
    else:
        rc = _store_state_value(client, gamestate)
    if len(rc.get("errors", [])):
        app.logger.error(f"Error updating state: {rc.errors}")
        return "Error", 500
    return "OK", 200


@app.route("/load/<ename>", methods=["GET"])
def load(ename: str):
    client = _start_client(ename)
    mid = _get_state_mid(client)
    if mid is None:
        return "No saved game", 404
    _, state = _get_state_id_and_value(client, mid)
    app.logger.info(f"Loaded state: {state}")
    return state, 200


# test with: flask run --host=0.0.0.0 --debug
