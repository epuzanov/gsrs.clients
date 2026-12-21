# gsrs.clients

`gsrs.clients` provides client implementations for the `gsrs` Python
namespace package.

## What is included

- `Gsrs`: a GSRS API client with search, iteration, fetch, validate, and save helpers.
- `Http`: a reusable HTTP client base built on the Python standard library.
- `AuthHandler`, `BasicAuthHandler`, `BearerAuthHandler`, `LegacyAuthHandler`,
  and `OAuth2AuthHandler`: urllib request handlers for static headers, HTTP
  Basic credentials stored in an `HTTPPasswordMgr`, static bearer tokens, GSRS
  legacy headers, and OAuth2 bearer tokens.
- `SsoHeaderAuthHandler`, `SessionCookieAuthHandler`, `LegacyAuthHandler`,
  `HeaderAuthHandler`, `ComputedTokenAuthHandler`, and `ApiKeyAuthHandler`:
  handlers for every GSRS authentication method (SSO trust headers, `ix.session`
  cookie, username/password, `auth-token`, and `auth-key`).
- `compute_gsrs_token`: helper that derives a GSRS `auth-token` from a username
  and API key.
- `OAuth2Token`: an OAuth2 bearer token provider with caching and automatic refresh.
- `Db`: a placeholder database client stub for future implementation.
- `Opsin`: a client for the [OPSIN](https://www.ebi.ac.uk/opsin/) IUPAC name
  resolver, which turns a systematic name into a public GSRS chemical substance.
- `ChemIDPlus`: a client for the NLM
  [ChemIDPlus](https://chem.nlm.nih.gov/) chemical dictionary, which turns a CAS
  registry number, a UNII or an InChIKey into a public GSRS substance.
- `EDQM`: a client for the EDQM knowledge base of European Pharmacopoeia
  monographs, which turns a monograph name or number into a public GSRS
  substance.
- `PubChem`: a client for the NIH
  [PubChem](https://pubchem.ncbi.nlm.nih.gov/) compound record store, which
  turns a CID, an InChIKey, a name or a CAS registry number into a public GSRS
  substance.
- `Converter` and `CmlConverter`: the exchange-format contract every client can
  be handed, and its CML implementation, which reads a CML document into GSRS
  substance JSON and renders substance JSON back into CML. Both directions take
  the payload as their only argument; the payload is the document itself and
  carries every fact the conversion needs, and the constructor is left with
  provenance only.
- `cml_to_molfile` and `molfile_to_cml`: the standalone CML/MOL transcriptions
  `CmlConverter` is built from.
- `XsltConverter`: an XSLT 3.0 driven converter between GSRS substance JSON
  and another format. The field mapping lives in a pair of stylesheets, so a
  site can revise them without touching Python. The converter owns no format
  of its own and validates nothing: it carries a document across and the
  stylesheets do the rest, so a direction whose stylesheet was not named hands
  its payload back as a plain `dict` copy. Both directions are payload-only,
  like every other `Converter`. It converts through the XSLT 3.0 processor the
  package depends on, and the pair is compiled when the converter is built, so
  a conversion is only the run itself.
- `FhirR5SubstanceConverter`, `FhirSMSSubstanceConverter`, and
  `GSRSPSubstanceConverter`: `XsltConverter` subclasses that each name one of
  the stylesheet pairs shipped with the package — plain FHIR R5
  `SubstanceDefinition`, the EMA SPOR SMS profile, and the GSRS Portable
  document — so a caller can convert without resolving the stylesheet paths.
- `Fhir`: a client for a FHIR server exposing any resource type. The resource
  collection is read from `base_url`, so a server exposing something other than
  `SubstanceDefinition` is addressed by naming it in the URL. It installs
  `FhirR5SubstanceConverter` when no converter is supplied, so
  substances arrive as GSRS substances
  and leave as FHIR resources, and it reads Bundles from a search and pages
  through them.
- `ValidationResponse`, `ValidationMessage`, and `ValidationLink`: pydantic
  models for GSRS validation output.

`resourceType` is a `gsrs.model` class, and it controls both the endpoint the
client talks to and the type it returns: `Gsrs(resourceType=Substance, ...)`
requests `/substances` and casts every payload to `gsrs.model.Substance`.
Passing `resourceType=None` (the default) selects raw mode, where records come
back as plain dictionaries. The lowercase `resource_type` argument is
accepted as well; both spellings are equivalent.

The entity segment a client addresses is `_resource_path`. `Http` takes the last
segment of `base_url` as that collection and keeps the rest as `base_url`, so
`https://example.test/api/v1` addresses `/api/v1` for the collection and
`/api/v1/{id}` for a record. Spelling the collection in the URL —
`Gsrs(base_url="https://example.test/api/v1/substances")` — moves it out of the
URL instead of duplicating it, and relative paths such as `whoami` and a
next-page link resolve against what remains. A client that builds its own URLs
(`Opsin`, `Fhir`) therefore names its collection itself and keeps `base_url` as
supplied; `Base` carries no `_resource_path`, since only a client that builds
URLs has a use for one.

The implementation also supports GSRS-specific API conventions documented by
the GSRS project, including JSON views and legacy `auth-username` /
`auth-password` header-based authentication. Views are not exposed as a
client argument: each operation picks the view GSRS requires (`key` for
`search`, `full` for `get` and `iterate`), and `save`, `validate`, and `approve`
send no view at all.

Both `Http` and `Gsrs` accept a single `auth` parameter containing an
`AuthHandler`. HTTP Basic and GSRS legacy credentials are kept in an
`HTTPPasswordMgr` and sent by `BasicAuthHandler` and `LegacyAuthHandler`;
static bearer tokens are sent by `BearerAuthHandler`, arbitrary headers by
`AuthHandler`, OAuth2 bearer tokens are handled by `OAuth2AuthHandler`, an
`AbstractBasicAuthHandler` subclass backed by `OAuth2Token`, and the remaining
GSRS methods (SSO trust headers, `ix.session` cookie, `auth-token`, and
`auth-key`) by the handlers described in
[GSRS authentication methods](#gsrs-authentication-methods). Tokens are cached,
refreshed automatically when they expire, and renewed once when an API request
is answered with `401 Unauthorized`.

The code is split into packages by layer, and each dependency points strictly
downwards. Every package is decomposed into one module per concern:

| Package | Modules | Contents |
| --- | --- | --- |
| `gsrs.transport` | `proxy`, `tls`, `headers`, `handlers`, `opener` | Lowest layer: proxy and `no_proxy` normalization, TLS context creation, response-header helpers, the `urllib` handler subclasses, and opener construction. Imports nothing else from the project. |
| `gsrs.responses` | `http`, `whoami`, `validation`, `version` | Data containers: the transport-level `HttpResponse` plus the pydantic GSRS API models (`WhoAmIResponse`, `ValidationResponse`, `EditInfo`, ...). |
| `gsrs.exceptions` | `exceptions` | Dependency-free exception hierarchy (`ClientError`, `HttpRequestError`, ...) that any layer may import. |
| `gsrs.converters` | `base`, `cml`, `xslt`, `fhir_r5_substance`, `fhir_sms_substance`, `gsrsp_substance`, `templates/` | The `Converter` contract plus `CmlConverter`, `XsltConverter` and the CML/MOL transcription helpers, together with the FHIR stylesheets in the `templates` data directory, the named converters over them (`FhirR5SubstanceConverter`, `FhirSMSSubstanceConverter`, `GSRSPSubstanceConverter`), and the shared EMA list data the stylesheets include. Builds on `exceptions` only, so any client can use it. |
| `gsrs.auth` | `base`, `header`, `token`, `basic`, `api_key`, `sso`, `session`, `bearer`, `oauth2` | The GSRS authentication handlers, `compute_gsrs_token`, and the `OAuth2Token` provider. Builds on `transport` and `exceptions`. |
| `gsrs.clients` | `base`, `http`, `gsrs`, `db`, `opsin`, `chemidplus`, `edqm`, `pubchem`, `fhir` | `Base` (the abstract contract, including `get` and `edits`), `Http` (requests and pagination), `Gsrs` (GSRS operations), the `Db` stub, the dictionary and catalogue clients `Opsin` (IUPAC name resolution), `ChemIDPlus` (a CAS dictionary), `EDQM` (a monograph catalogue) and `PubChem` (a compound record store), and `Fhir` (FHIR clients for any resource type), on top of `auth`, `converters`, `responses`, and `transport`. |

`gsrs.clients.http` still re-exports the public names it builds on, so
imports such as `from gsrs.clients.http import AuthHandler` keep working.
In application code, import from `gsrs.clients`.


## Installation

Install the package:

```bash
pip install gsrs-clients
```

Install the companion `gsrs.model` package in the same environment before using
`Gsrs`.

`XsltConverter` converts through an XSLT 3.0 processor, which the package
depends on and installs with it. The bundled stylesheets speak FHIR
`SubstanceDefinition`; a stylesheet pair for any other format uses the same
processor.

Install the package in editable mode for local development:

```bash
pip install -e .
```

## Usage

```python
from gsrs.model import Substance
from gsrs.clients import Gsrs, LegacyAuthHandler, ValidationResponse

client = Gsrs(
    resourceType=Substance,
    base_url="https://example.test/api/v1/substances",
    auth=LegacyAuthHandler("username", "password"),
)

identifiers = client.search("name:aspirin")
substance = client.get(identifiers[0])
validation: ValidationResponse = client.validate(substance)

for substance in client.iterate("name:aspirin"):
    print(substance)

client.close()
```

`substance` above is hydrated through `gsrs.model.Substance`, and `validation`
is a typed GSRS validation response with structured `messages`.

Use a second client when you want the untyped API payload:

```python
raw_client = Gsrs(
    base_url="https://example.test/api/v1/substances",
    auth=LegacyAuthHandler("username", "password"),
)

raw_record = raw_client.get(identifiers[0])
```

`raw_record` is the plain dictionary returned by the API; `get`, `iterate`,
`save`, and `approve` all return raw JSON in this mode.

## Reading a record's edit history

`edits` lists the changes a record has been through, which is what tells you
which versions `get` can take back:

```python
for entry in client.edits(identifiers[0]):
    print(entry.version, entry.created)   # '3', datetime(...)

client.get(identifiers[0], version=client.edits(identifiers[0])[-1].version)
```

Each `EditInfo` carries the version the edit produced as a string — the same
text `get`'s `version` argument takes — and the moment it was made as a
`datetime`. A service that reports no timestamp leaves `created` as `None`
rather than making the history unreadable, and any other field the service sends
is kept alongside the two.

GSRS dates each entry in epoch milliseconds and describes it as the edit that
produced the version rather than as a snapshot of it; FHIR states the record
and its type on each entry instead. Either way an entry also names the record
it belongs to — `refid` — and what that record is — `kind`:

```python
entry = client.edits(identifiers[0])[0]
entry.version     # '9'
entry.created     # datetime(2023, 9, 4, 12, 10, 46, 344000, tzinfo=UTC)
entry.refid       # '736abbe7-e446-42e0-bce0-64c3865eabfe'
entry.kind        # 'ix.ginas.models.v1.ChemicalSubstance'
entry.editor      # 'aaaaa.bbbbb@ccccc.dd' - GSRS only
entry.comments    # 'SCS' - GSRS only
```

`refid` is the identifier of the record the entry is an edit of, and `kind`
is what that record is: the class GSRS recorded, or the `resourceType` the FHIR
resource states (`SubstanceDefinition`). `editor` and `comments` describe the
change GSRS recorded. FHIR keeps no edit record of its own, so they are `None`
there unless the resource contains a `Provenance`, in which case they are read
from it — see below. A FHIR entry with no resource — a deleted version — names
both in its request URL instead.

A FHIR resource that contains a `Provenance` does carry the edit facts, so they
are read from it: the `reason` text becomes `comments` and the `who` of its
agent becomes `editor` (`display` when the reference has one, otherwise its
`reference` or `identifier` value). That is how a record exported from GSRS and
stored on a FHIR server keeps its editor and reason across the round trip.

`edits` is part of the client contract, so every client answers it:

| Client | History | Notes |
|---|---|---|
| `Gsrs` | `{collection}/{id}/@edits` | The edit that produced each version, paged like any other collection, so every page is read. |
| `Fhir` | `{base_url}/{id}/_history` | Read from the Bundle entries, which carry `meta.versionId` and `meta.lastUpdated`; a deleted version, which has no resource, is read from its `request` and `response`. A contained `Provenance` supplies `editor` and `comments`. |
| `Opsin` | — | A name either resolves or it does not, so it raises `NotImplementedError`. |
| `ChemIDPlus` | — | A registry number either exists or it does not, so it raises `NotImplementedError`. |
| `EDQM` | — | A monograph is published as it stands, so it raises `NotImplementedError`. |
| `PubChem` | — | A CID either exists or it does not, so it raises `NotImplementedError`. |
| `Db` | — | A stub, so it raises `NotImplementedError`. |

## Resolving IUPAC names with OPSIN

`Opsin` is a second backend. It does not talk to GSRS at all: it sends a
systematic name to the OPSIN resolver, which interprets IUPAC nomenclature and
returns a structure. There is no identifier to fetch and nothing to write, so
the name is the identifier and `get`, `search`, and `iterate` are the
operations that make sense.

```python
from gsrs.clients import Opsin
from gsrs.model import ChemicalSubstance

opsin = Opsin(resource_type=ChemicalSubstance)

substance = opsin.get("2-acetoxybenzoic acid")

print(substance.is_public())          # True
print(substance.structure.molfile)    # V2000 connection table
print(substance.names[0].name)        # 2-acetoxybenzoic acid
print(substance.references[0].tags)   # ['PUBLIC_DOMAIN_RELEASE']

opsin.close()
```

`get` takes the IUPAC name as the identifier; the `version` argument is
accepted for compatibility with the `Base` contract and ignored, because OPSIN
keeps no record history. When OPSIN cannot interpret the name, `get` returns
`None`. `search` returns the requested name only when it converts into a
structure, so it is its own single result; a name OPSIN cannot interpret yields
nothing, and a blank query returns `[]` without a request:

```python
opsin.search("2-acetoxybenzoic acid")  # ['2-acetoxybenzoic acid']
opsin.search("aspirin")                # [] - OPSIN only reads systematic names
opsin.search("   ")                    # [] - no request is made
opsin.get("aspirin")                   # None
```

`iterate` is `get` returned as an iterator, and the query is a single name, the
same as every other client. It yields one element — exactly what `get` returns
for that name, including `None` when the name does not convert — and `None` or a
blank query yields nothing, because there is no record store to page through:

```python
for substance in opsin.iterate("benzene"):
    print(substance.names[0].name)     # benzene

list(opsin.iterate("aspirin"))         # [None] - get("aspirin") is None too
list(opsin.iterate())                  # []
```

Like every client, what `get` returns follows `resource_type`. Without one the
payload is a plain `dict`, which is useful when `gsrs.model` is not installed:

```python
raw = Opsin()
payload = raw.get("benzene")           # dict
payload["structure"]["molfile"]        # V2000 connection table
raw.close()
```

The returned substance is public at every level, so it can be published without
further edits:

- `access` is empty on the substance, on its structure, and on its moiety.
- `names` holds the molecule name OPSIN wrote into the document — the requested
  IUPAC string — typed as a systematic name, and it cites the release reference.
- `references` holds one `Reference` with `publicDomain=True` and the
  `PUBLIC_DOMAIN_RELEASE` tag, which the structure cites as well. Its `url` is
  the resolver endpoint naming the document's molecule, such as
  `https://www.ebi.ac.uk/opsin/ws/benzene.cml`.
- `structure` carries the MOL file transcribed from the document.

The client speaks OPSIN's documented [web
service](https://www.ebi.ac.uk/opsin/#webservice): the base URL is
`https://www.ebi.ac.uk/opsin/ws` and a lookup is a `GET` to
`{base}/{CHEMICAL_NAME}.{EXTENSION}` with the name URL-encoded. The documented
extensions are `.smi`, `.cml` and `.no2d.cml`, `.stdinchi`, `.stdinchikey`,
`.inchi`, `.png`, `.svg`, and `.json`. The client asks for `.cml`, and the CML
file it receives is the payload: it carries the molecule name together with 2D
coordinates, element types, and bond orders, which is everything a V2000
connection table needs. That CML already lists every atom, hydrogens included,
so the conversion is a direct transcription. The conversion itself lives in
[`CmlConverter`](#converters), which `Opsin` installs for you:

```python
from gsrs.converters import cml_to_molfile

cml = '<cml ...><molecule><atomArray><atom id="a1" elementType="C" x2="0" y2="0"/></atomArray></molecule></cml>'
print(cml_to_molfile(cml))
```

OPSIN is read-only, so `save`, `validate`, and `approve` raise
`NotImplementedError`. An uninterpretable name is a normal outcome and not an
error: OPSIN answers `404` with a plain-text explanation and `get` returns
`None`. A transport failure, an unexpected status, or a document that is not
readable CML raises instead (`OpsinParseError` or a `ConversionError`).

## Reading dictionary records

`ChemIDPlus`, `EDQM`, and `PubChem` are the three dictionary backends. None of
them is a record store: a registry number, a monograph number or a CID either
exists or it does not, and there is nothing to write back, so each implements
`get`, `search`, and `iterate` over its own identifier and leaves `save`,
`validate`, and `approve` raising `NotImplementedError`.

Each one speaks its own published interface and answers JSON or HTML, and none
of those formats is a GSRS exchange format, so the substance is built directly
as GSRS substance JSON rather than by a converter.

### ChemIDPlus

`ChemIDPlus` reads the ChemIDPlus API: the base URL is
`https://chem.nlm.nih.gov/api`, and a record is addressed under `/data` by a
registry number (`/data/rn/equals/{rn}`), a UNII
(`/data/unii/equals/{unii}`), or an InChIKey
(`/data/ik/equals/{inchikey}`):

```python
from gsrs.clients import ChemIDPlus
from gsrs.model import ChemicalSubstance

chemidplus = ChemIDPlus(resource_type=ChemicalSubstance)

substance = chemidplus.get("50-78-2")

print(substance.substanceClass)        # chemical
print(substance.names[0].name)         # Aspirin
print(substance.structure.molfile)     # V2000 connection table
print(substance.references[0].tags)    # ['PUBLIC_DOMAIN_RELEASE']

chemidplus.close()
```

The CAS registry number is the identifier, and `search` accepts any of the three
forms the API addresses, asking the service with the lightest form of the record
(`?data=id`) so a match is a match:

```python
chemidplus.search("50-78-2")                        # ['50-78-2'] - a registry number
chemidplus.search("BSYNRYMUTXBXSQ-UHFFFAOYSA-N")    # ['50-78-2'] - an InChIKey
chemidplus.search("   ")                            # [] - no request is made
```

The MOL file the record stores (`?data=mol`) is already the structure GSRS
keeps, so it is recorded as the `structure` as written. A record that carries no
MOL file names a concept rather than a molecule: `substanceClass` is then
`concept` and the substance carries its name and code only. Both the `404` the
API answers for a missed lookup and a `200` with an empty `results` list are a
normal outcome, so `get` returns `None` for either.

The substance is public at every level — an empty `access` list on the
substance, its names, its codes and its structure, and a
`PUBLIC_DOMAIN_RELEASE` reference that all of them cite.

Note that the ChemIDPlus API has been retired by NLM: a request to the base URL
is redirected to a deprecation notice. The client speaks the documented API as
published and is exercised against a fake session in the test suite.

### EDQM

`EDQM` reads the EDQM knowledge base of European Pharmacopoeia monographs: the
base URL is `https://extranet.edqm.eu/4DLink1/4DCGI`, a name is looked up with
the public search form, and every match links a `Web_View/mono/{ident}` page
that is what the client reads:

```python
from gsrs.clients import EDQM
from gsrs.model import Substance

edqm = EDQM(resource_type=Substance)

substance = edqm.get("49")

print(substance.substanceClass)        # concept
print(substance.names[0].name)         # Substance EDQM 49
print(substance.codes[0].codeSystem)   # EDQM (KNOWLEDGE BASE)

edqm.search("paracetamol")             # ['49']
edqm.close()
```

The monograph number is the identifier and the name is what `search` takes. A
name that matches more than one monograph is not resolved: rather than guess
which monograph a caller meant, `search` returns `[]`:

```python
edqm.search("paracetamol")   # ['49']
edqm.search("acid")          # [] - the service matches nothing
edqm.search("   ")           # [] - no request is made
```

A monograph page is a table of labelled rows, and in the default simple mode it
is read only to find out whether the monograph exists: the substance carries the
generated name `Substance EDQM {ident}`. Passing `simple_substance=False` reads
the page itself and records the English, French and Latin names it lists, each
in its own language:

```python
edqm = EDQM(resource_type=Substance, simple_substance=False)
substance = edqm.get("49")
print([name.name for name in substance.names])
# ['Paracetamol', 'Paracétamol', 'Paracetamolum']
```

A `Pharmeuropa` note and a supplement publication note become references of
their own, recorded as `PHARMEUROPA` and `EP` documents, and the name they
belong to cites them alongside the monograph reference — so the citation names
the volume a name was published in rather than the database it was read from. A
monograph whose `Status` is not `In use` describes no substance yet, and `get`
returns `None` for it, as it does for a number the catalogue has no page for.

A monograph carries no structure, so the substance is a `concept` in both modes.
Like the other dictionary clients, it is public at every level — an empty
`access` list on the substance, its names and its codes, and a
`PUBLIC_DOMAIN_RELEASE` reference that all of them cite.

### PubChem

`PubChem` reads the PubChem PUG REST interface: the base URL is
`https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound`, and a record is named by
CID (`/cid/{cid}/...`), by InChIKey (`/inchikey/{key}/...`) or by name
(`/name/{name}/...`), where a name may be a trivial name, a systematic name or a
CAS registry number:

```python
from gsrs.clients import PubChem
from gsrs.model import ChemicalSubstance

pubchem = PubChem(resource_type=ChemicalSubstance)

substance = pubchem.get("2244")

print(substance.substanceClass)         # chemical
print(substance.structure.inchiKey)     # BSYNRYMUTXBXSQ-UHFFFAOYSA-N
print(substance.codes[0].codeSystem)    # PUBCHEM

pubchem.search("BSYNRYMUTXBXSQ-UHFFFAOYSA-N")   # ['2244']
pubchem.close()
```

The CID is the identifier and must be a positive integer; the client rejects
anything else before sending it, because the service answers such a request with
`400`. `search` sends an InChIKey to the `/inchikey` endpoint and everything else
to the `/name` endpoint, and returns the CIDs the lookup matches:

```python
pubchem.search("aspirin")                  # ['2244']
pubchem.search("50-78-2")                  # ['2244'] - a CAS registry number
pubchem.search("BSYNRYMUTXBXSQ-UHFFFAOYSA-N")  # ['2244']
```

The structure is recorded from the `InChI` and `InChIKey` properties the record
answers, so it holds the InChI pair rather than a MOL file. The API does publish
a `/cid/{cid}/SDF` operation, which the client does not fetch: the InChI pair is
what GSRS stores and is enough to identify the molecule. A record with no
structure is a `concept` rather than a `chemical`.

A lookup that matches nothing answers `404` with a `Fault` payload, which is a
normal outcome, so `get` returns `None` for it.

## Converters

A client speaks one exchange format, so it takes one converter. Pass it as the
`converter` argument and every payload the service returns is converted before
it is cast to `resource_type`, while every payload the client sends is rendered
back into that format:

```python
from gsrs.clients import CmlConverter, Opsin

opsin = Opsin(converter=CmlConverter(citation="OPSIN"))
```

Two protected helpers wrap the converter and are the only places it is called:
`_convert_from` runs `from_target` over an inbound payload and `_convert_to`
runs `to_target` over an outbound one. Both are identities when no converter is
set, so a subclass never has to check for `None`.

`_cast_payload` is the single place where an inbound payload is turned into a
model, and it composes `_convert_from`:

1. `None` is returned untouched.
2. `_convert_from` turns the payload into GSRS substance JSON.
3. When `resource_type` is set, `model_validate` casts the result.

`Gsrs.save` and `Gsrs.validate` send their body through `_convert_to`, so the
service receives the same format it answers in. A converter that renders text
rather than JSON — CML, for instance — returns a `str`, which `Http` sends as
the request body with the `Content-Type` the caller supplied.

When no converter is given — or it is `None` — the payload reaches
`model_validate` exactly as the service returned it. A client that already
speaks GSRS JSON therefore needs no converter at all, and `Gsrs` and `Http` do
not install one.

`Converter` is the abstraction; subclass it and implement both directions:

```python
from gsrs.converters import Converter

class SmilesConverter(Converter):
    def from_target(self, payload):
        """Turn a SMILES string into GSRS substance JSON."""
        ...

    def to_target(self, payload):
        """Render GSRS substance JSON as a SMILES string."""
        ...

smiles = SmilesConverter()
```

Both methods take exactly one argument, the payload, and nothing else. Every
fact a conversion needs must therefore travel in the payload; what the
constructor keeps is provenance — where the payload came from and how to cite
it — so a configured converter is the whole contract and `_cast_payload` can
call it without knowing anything else:

```python
class SmilesConverter(Converter):
    def __init__(self, *, citation="SMILES"):
        self.citation = citation

    def from_target(self, payload):
        return {"substanceClass": "chemical", "smiles": payload["smiles"],
                "references": [{"citation": self.citation}]}

    def to_target(self, payload):
        return payload["smiles"]
```

The pair is named `from_target` and `to_target` because `from` is a Python
keyword. Any data the payload cannot be converted from or to raises
`ConversionError`, a `ClientError` subclass.

`CmlConverter` is the built-in implementation. `from_target` reads a CML
document and wraps it in the public substance shape GSRS expects: one
systematic name, one structure holding the transcribed `molfile`, one moiety
carrying the same structure, and a `PUBLIC_DOMAIN_RELEASE` reference all three
cite. It is constructed from two values only — the citation to attribute the
reference to, and the base URL the document was fetched from:

```python
from gsrs.converters import CmlConverter

converter = CmlConverter(
    citation="OPSIN",
    base_url="https://www.ebi.ac.uk/opsin/ws",
)

payload = converter.from_target(cml)
payload["structure"]["molfile"]      # V2000 connection table
payload["names"][0]["name"]          # read from the document's <name>
payload["references"][0]["url"]      # https://www.ebi.ac.uk/opsin/ws/benzene.cml

converter.to_target(payload)         # back to a CML document
```

The payload is the document itself, a `str`, and nothing else: everything the
conversion reports is read out of it. Its `<name>` element names the substance;
its `<atomArray>` and `<bondArray>` supply the atom count, element types,
formal charges, bond orders, and 2D coordinates. Nothing outside the document is
consulted, so a payload of any other shape — a mapping, or an OPSIN JSON
envelope with the document under `cml` — is refused with a `ConversionError`.

The reference URL is rebuilt as the resolver endpoint for the document name:
`base_url` + the URL-encoded name + `.cml`. It is left out when there is no
`base_url` or the document carries no name. A fresh reference id is minted on
every conversion. `to_target` reads the structure's `molfile` — falling back to
the first moiety — to render the document. CML also stands alone when a
substance is not involved: `cml_to_molfile` and `molfile_to_cml` convert in
either direction.

### FHIR

`XsltConverter` converts between GSRS substance JSON and whatever format a pair
of stylesheets speaks, and names no format itself. The pair that speaks FHIR
ships in the `templates` directory of `gsrs.converters` as
`export-substance-gsrs-fhir-json.xsl` and
`import-substance-gsrs-fhir-json.xsl`, and a caller hands those two over
explicitly:

```python
from pathlib import Path

import gsrs.converters
from gsrs.converters import XsltConverter

stylesheets = Path(gsrs.converters.__file__).parent / "templates"
converter = XsltConverter(
    export_stylesheet=stylesheets / "export-substance-gsrs-fhir-json.xsl",
    import_stylesheet=stylesheets / "import-substance-gsrs-fhir-json.xsl",
)

document = converter.to_target(payload)     # substance JSON -> dict
substance = converter.from_target(document)  # dict, text or bytes -> substance JSON
```

Both directions are optional, and a direction without a stylesheet hands its
payload back as a plain `dict` copy: the converter has no format to fall back
on, so it never picks a mapping the caller did not ask for. `Fhir` names the
bundled pair for you, which is why a client needs no stylesheet of its own.

Three converters name a bundled pair for a caller, so the paths above do not
have to be written out. Each is an `XsltConverter` subclass that compiles its
own pair in the constructor:

```python
from gsrs.converters import (
    FhirR5SubstanceConverter,
    FhirSMSSubstanceConverter,
    GSRSPSubstanceConverter,
)

converter = FhirR5SubstanceConverter()     # GSRS substance JSON <-> FHIR R5
converter = FhirSMSSubstanceConverter()    # GSRS substance JSON <-> EMA SMS profile
converter = GSRSPSubstanceConverter()      # GSRS substance JSON <-> GSRS Portable
```

`FhirR5SubstanceConverter` speaks plain FHIR R5 `SubstanceDefinition`,
`FhirSMSSubstanceConverter` the EMA SPOR SMS profile, and
`GSRSPSubstanceConverter` the GSRS Portable document. `Fhir` installs the first
of these when the caller names no converter.

`to_target` returns a `dict` rather than text, because the format is JSON:
`json.dumps` writes it and a caller can inspect it as it stands. `from_target`
accepts the document as JSON text, as `bytes`, as an already-parsed mapping, or
as a pydantic model. A document that cannot be read as JSON at all is rejected
with a `ConversionError`; no check is made on what the document contains,
because the converter is not bound to one format.

The stylesheets need an XSLT 3.0 processor, which the package installs with
it: `saxonche` is a hard dependency, so `import gsrs.converters.xslt` needs it
and a missing processor is an `ImportError` at import time. Both stylesheets are
compiled in the constructor, so a stylesheet that is missing, malformed or not
XSLT 3.0 is reported when the converter is built rather than partway through a
run, and every later conversion is a run over an already prepared stylesheet.
`export_stylesheet` and `import_stylesheet` let a caller swap in a revised or
extended pair — a site-specific vocabulary, an extra extension — without
touching the class. A stylesheet is a path, or the bare name of one that ships
in `gsrs.converters`, which is looked up in its `templates` directory; one that
is not found is refused in the constructor with a `ConversionError`.

Beside the GSRS pair, the `templates` directory ships an EMA-flavoured pair,
`export-substance-ema-fhir-json.xsl` and `import-substance-ema-fhir-json.xsl`,
which fill in the SPOR referential list terms the EMA profile expects. Both pull
their vocabulary
from `ema-rms-lists.xsl` with `xsl:include`, so a term is recorded once and the
two directions cannot drift apart. Those tables were transcribed from the EMA
list export at build time; nothing reads a data file at run time.

Every entry in that file has the same shape, `map { "value": ..., "label": ... }`.
`value` is the GSRS side of the mapping and `label` the list's own display
name, so `ema:index` builds the reverse lookup the export needs from either
field and no table needs a second copy keyed the other way. A list GSRS has no
field for — the domain a substance is in, or the publication status, whose two
terms each side reaches from a different GSRS field — carries the label alone.
The file also names the list ids and the terms a list falls back on, so the
stylesheets reach a coded value through `ema:list-system` and the term
variables rather than repeating SPOR urls and term ids. That keeps every EMA
list value in one file: a term a stylesheet writes but the file does not carry
is the only way a hardcoded id gets back in, and there is currently none. The
import direction ignores the FHIR `id` field rather than restoring it as a
`uuid`:
an identifier minted by the sending system means nothing to the receiving one,
so importing a substance is always a create. Reference uuids carried inside a
`Reference` are still read, since those point at substances that do exist.
Every imported name carries a `type`, because GSRS expects one: a `name.type`
that is present is kept, and a missing or empty one falls back to `cn`, the
chemical name.

A name may also cite a referential list term, and the EMA pair carries that
citation across as a GSRS reference. The FHIR side writes it as a
`name.source` naming list `100000000009`, whose last `identifier.value` segment
is the term id; the GSRS side writes one `EMA LIST` reference per cited term
and points the name's `references` at it. Because a term is a property of the
list rather than of the substance, the import mints a fresh reference uuid for
each one and gives names citing the same term the same uuid, so a term is
stored once however many names quote it. The citation is the term's label from
`ema-rms-lists.xsl`, which is what the export reads back to recover the term
id; a term the table does not name keeps its id as the citation so the
citation is still traceable, and a GSRS reference whose citation is not a list
label is left out rather than exported as a source pointing at no term. The
profile does not use a contained `DocumentReference` for these, so neither
direction writes one and `contained` still holds only the `Provenance`.

The export identifies the resource by the substance's own SMS number, not by
the GSRS row key. It takes the code GSRS marks `type: "PRIMARY"` from code
system `SMSID` or `SMS_ID` and writes it as both `id` and `identifier.value`;
when the substance carries no such code, both keys are omitted rather than
filled with a uuid. That is deliberate: FHIR treats `id` as a server-assignable
handle and the GSRS uuid names a row in one database, so a document carrying it
as an `id` claims an identity a reader of another system cannot resolve. The
same rule covers the nested ids, so `name`, `code` and `source` entries are
written without an `id` — the reference uuid a `source` was resolved from stays
in GSRS and only the list term id it stands for is exported.

A GSRS name may not be stored without a citation, but an EMA document does not
always say where a name came from — in `ibuprofen.json` only 3 of 35 names
carry a `source`. The import therefore writes one default reference of docType
`EMA LIST` with the citation `EMA import`, `publicDomain: true` and the
`PUBLIC_DOMAIN_RELEASE` tag, and every name cites it, whether or not the name
also names a list term. The default is unconditional so no name can be stored
without a citation, and one default serves the whole import: the substance
holds a single such reference however many names rely on it. A name that also
cites terms lists the default first and its terms after it. The default
carries no list term, so the export skips it instead of inventing a `source`
for it.

Publication state rides on two more EMA conventions. A `status` coding from
list `200000005003` carries either `Current` or `Non-Current`, and the latter
is what GSRS calls `deprecated`, so the import writes `deprecated: true` and
leaves off the `status` it would otherwise set; the export reads that flag
back to a `Non-Current` coding. A substance that is not deprecated is imported
as `pending` rather than `approved`, because an EMA document describes a
registration and nothing in it can stand as a GSRS review. A name follows the
same `Non-Current` rule, so a deprecated name carries the flag. An element's
`dataClassification` extension, from list `200000004983`, decides its
`access`: `Public` means the element may be published as it stands and GSRS
spells that `[]`, while `Confidential` or any other value restricts it to
`["protected"]`. An element that carries no classification at all is treated
as restricted, because silence about who may read an element is not a
statement that anyone may. Both keys are written on every element for that
reason — an empty `access` is a decision, and omitting the key would let the
server make one.

The import reproduces a substance's identity and nothing beyond it, so every
substance it writes is a `concept`. The FHIR `category` does not choose the
class even when it names one, because a concept is the class that holds names
and codes without claiming a structure, and that is the whole of what this
direction carries. The FHIR `structure`, `relationship` and `property` blocks
are skipped rather than emptied: an imported substance has no `structure`, no
`relationships` and no `properties`, since a structure transcribed into GSRS
would have to be reconciled with the registration the substance belongs to, a
relationship would have to be resolved against substances this import never
writes, and an EMA property is a regulatory observation rather than the
measured value GSRS stores. The export mirrors that and writes no
`relationship` and no `property`, so the two directions carry the same blocks.

## Reading and writing FHIR substances

`Fhir` is the client for a server that speaks FHIR. It installs
`FhirR5SubstanceConverter`, so nothing else is needed to speak substances rather
than resources:

```python
from gsrs.clients import Fhir

fhir = Fhir(base_url="https://example.test/fhir/SubstanceDefinition")

substance = fhir.get("01000000-0000-0000-0000-000000000001")
substance["substanceClass"]  # 'chemical'

versioned = fhir.get("01000000-0000-0000-0000-000000000001", version="2")

fhir.search("name=aspirin")                  # ['<uuid>', ...]
list(fhir.iterate("name=aspirin&_count=10"))  # substance payloads

fhir.edits("01000000-0000-0000-0000-000000000001")  # [EditInfo, ...]

fhir.save(substance)    # PUT when the uuid renders an 'id', POST when it does not
fhir.validate(substance)  # ValidationResponse, read from the OperationOutcome

fhir.close()
```

`base_url` addresses the resource collection, so `get` reads
`{base_url}/{id}` and a version adds `/_history/{vid}`. A server exposing a
different resource type is addressed by naming it in the URL, as in
`https://host/fhir/Medication`; pass `converter` to replace the bundled converter
with your own `Converter` — the default is installed only when no converter is
supplied, and that instance is shared by every client that names none.

A search is a `GET` on the collection with the query appended verbatim: FHIR
gives `:` and `|` meaning, so the client does not parse and re-encode it. The
answer is a Bundle, which the client walks through
`link[relation=next]`, so `search` and `iterate` cover every page without the
caller seeing one. `search` returns the resource identifiers, and `iterate`
yields the substances themselves; neither uses the GSRS `top`/`skip` paging,
which a FHIR server does not understand.

`save` decides between create and update by inspection: a substance whose uuid
renders an `id` is updated with `PUT` on that resource, and one that renders
none is created with `POST` on the collection. `validate` runs the FHIR
`$validate` operation and reads the `OperationOutcome` it answers with into a
`ValidationResponse`: each `issue` becomes a `ValidationMessage`, with
`diagnostics` as its `message`, `severity` as its `messageType` (`error` and
`fatal` are GSRS `ERROR`, `warning` is `WARNING`, `information` is `INFO`), and
the failed constraint as its `messageId`. `valid` is derived from the severities
— a resource that drew only warnings was accepted. Because a FHIR issue carries
no more than that, `ValidationMessage` reports only what GSRS itself reports:
the discriminator, message, message type, action type, message id, the two
change flags, and the links. That reading is
`Fhir.from_operation_outcome`, which stands on its own for an outcome already in
hand. FHIR also has no approval operation, so `approve` raises
`NotImplementedError`.

## Authentication

Authentication is configured with a single `auth` parameter. It must be an
`AuthHandler` instance, and every supported authentication method is an
`AuthHandler` subclass.

HTTP Basic credentials are stored in an `HTTPPasswordMgr` and sent by
`BasicAuthHandler`:

```python
from gsrs.model import Substance
from gsrs.clients import BasicAuthHandler, Gsrs

client = Gsrs(
    resourceType=Substance,
    base_url="https://example.test/api/v1/substances",
    auth=BasicAuthHandler("username", "password"),
)
```

GSRS legacy `auth-username` / `auth-password` headers are sent by
`LegacyAuthHandler`:

```python
from gsrs.model import Substance
from gsrs.clients import Gsrs, LegacyAuthHandler

client = Gsrs(
    resourceType=Substance,
    base_url="https://example.test/api/v1/substances",
    auth=LegacyAuthHandler("username", "password"),
)
```

Use `BearerAuthHandler` when you already have an OAuth2 access token:

```python
from gsrs.model import Substance
from gsrs.clients import BearerAuthHandler, Gsrs

client = Gsrs(
    resourceType=Substance,
    base_url="https://example.test/api/v1/substances",
    auth=BearerAuthHandler("eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9..."),
)
```

Use `OAuth2AuthHandler` to let the client obtain and refresh tokens. The
default `client_credentials` grant authenticates the client with HTTP Basic
auth:

```python
from gsrs.model import Substance
from gsrs.clients import Gsrs, OAuth2AuthHandler, OAuth2Token

client = Gsrs(
    resourceType=Substance,
    base_url="https://example.test/api/v1/substances",
    auth=OAuth2AuthHandler(
        OAuth2Token(
            token_url="https://example.test/oauth2/token",
            client_id="gsrs-clients",
            client_secret="secret",
            scope="gsrs.read gsrs.write",
        )
    ),
)
```

`OAuth2AuthHandler` also accepts a mapping of `OAuth2Token` arguments. The
`password` grant (resource owner password credentials) is available for GSRS
deployments that issue tokens for a user:

```python
client = Gsrs(
    resourceType=Substance,
    base_url="https://example.test/api/v1/substances",
    auth=OAuth2AuthHandler(
        {
            "token_url": "https://example.test/oauth2/token",
            "client_id": "gsrs-clients",
            "client_secret": "secret",
            "grant_type": "password",
            "username": "gsrs-user",
            "password": "gsrs-password",
        }
    ),
)
```

Arbitrary authentication headers can be sent with the base `AuthHandler`:

```python
from gsrs.model import Substance
from gsrs.clients import AuthHandler, Gsrs

client = Gsrs(
    resourceType=Substance,
    base_url="https://example.test/api/v1/substances",
    auth=AuthHandler({"X-API-Key": "secret-key"}),
)
```

`OAuth2Token` also accepts `audience`, `extra_params`, `client_auth` (`basic`
or `body`), `timeout`, and `leeway`. An explicit `Authorization` header always
takes precedence over the configured handler.

### GSRS authentication methods

Besides Basic and OAuth2, the handlers cover every method described in
[the GSRS backend login process](https://github.com/ncats/gsrs3-main-deployment/blob/main/docs/the-backend-login-process.md).
A GSRS server evaluates them in this order, and each method below is
independent: pick the single handler that matches how your deployment
authenticates clients.

1. SSO proxy trust headers
2. `ix.session` session cookie
3. `auth-username` plus `auth-password`
4. `auth-token` (computed token)
5. `auth-key` (API key) plus `auth-username`

#### SSO trust headers

`SsoHeaderAuthHandler` sends the username, and optionally the e-mail and roles,
in the headers your SSO proxy is configured to trust
(`ix.authentication.usernameheader`, `useremailheader`, `userrolesheader`):

```python
from gsrs.model import Substance
from gsrs.clients import Gsrs, SsoHeaderAuthHandler

client = Gsrs(
    resourceType=Substance,
    base_url="https://gsrs.example.test/api/v1/substances",
    auth=SsoHeaderAuthHandler(
        "gsrs-user",
        username_header="OAM_REMOTE_USER",
        email="user@example.test",
        email_header="OAM_REMOTE_EMAIL",
        roles=["Query", "Updater"],
        roles_header="OAM_REMOTE_ROLES",
    ),
)
```

Roles are joined with `;` (GSRS splits them on that separator) unless you pass an
already formatted string, and `roles_separator` changes the separator.

#### Session cookie

`SessionCookieAuthHandler` sends `Cookie: ix.session=<id>`. Pass a known
session id, or pass `credentials` and let the handler log in and capture the
cookie from the `Set-Cookie` response header:

```python
from gsrs.model import Substance
from gsrs.clients import Gsrs, LegacyAuthHandler, SessionCookieAuthHandler

auth = SessionCookieAuthHandler(credentials=LegacyAuthHandler("user", "secret"))
client = Gsrs(
    resourceType=Substance,
    base_url="https://gsrs.example.test/api/v1/substances",
    auth=auth,
)

client.whoami()  # logs in and captures ix.session
print(auth.session_id)
client.whoami()  # reuses the cookie, credentials stay available as fallback
```

GSRS only creates a session for an already authenticated request, so the
credentials are still sent after the cookie is captured; that way GSRS falls
back to them when the stored session expires. Pass `cookie_name` if the
deployment changed `gsrs.sessions.sessionCookieName`, `capture=False` to keep
the id static, and `session_id` when the session was created elsewhere.

#### Computed token

GSRS does not store tokens: the server derives them as
`sha1(canonicalTimestamp + username + key)`. `ComputedTokenAuthHandler` derives
the token locally from the username and API key (`key` in the `api/v1/whoami`
response), so it keeps working while the canonical timestamp rolls over:

```python
from gsrs.model import Substance
from gsrs.clients import ComputedTokenAuthHandler, Gsrs

client = Gsrs(
    resourceType=Substance,
    base_url="https://gsrs.example.test/api/v1/substances",
    auth=ComputedTokenAuthHandler("gsrs-user", "BPwnt6sw8yTSfOqjjhNr"),
)
```

`HeaderAuthHandler` sends a token you obtained yourself, for example
`computedToken` from `whoami`. Pass a zero argument callable instead of a string
to refresh short lived tokens per request:

```python
from gsrs.model import Substance
from gsrs.clients import Gsrs, HeaderAuthHandler

client = Gsrs(
    resourceType=Substance,
    base_url="https://gsrs.example.test/api/v1/substances",
    auth=HeaderAuthHandler(lambda: fetch_current_token()),
)
```

Both handlers send `auth-token`; use `header=` to send the token under a
different name. `compute_gsrs_token(username, key)` is exported for callers that
need the token value itself, and `time_resolution_ms` matches
`gsrs.tokens.timeResolutionMS` (default `86400000`, one day).

#### API key

`ApiKeyAuthHandler` sends the long lived API key in `auth-key` along with
`auth-username`, which GSRS uses to look up the user profile:

```python
from gsrs.model import Substance
from gsrs.clients import ApiKeyAuthHandler, Gsrs

client = Gsrs(
    resourceType=Substance,
    base_url="https://gsrs.example.test/api/v1/substances",
    auth=ApiKeyAuthHandler("BPwnt6sw8yTSfOqjjhNr", username="gsrs-user"),
)
```

Some legacy examples and proxies use `auth-user` instead of `auth-username`;
set `user_header="auth-user"` for those, or `user_header=None` to send the key
alone.

### Self-signed certificates

`Http`, `Gsrs`, and `OAuth2Token` accept `verify_ssl` (default `True`). Set it to
`False` to accept self-signed or otherwise unverified TLS certificates. Configure
it on the client for API requests and on `OAuth2Token` for token requests:

```python
from gsrs.model import Substance
from gsrs.clients import Gsrs, OAuth2AuthHandler, OAuth2Token

client = Gsrs(
    resourceType=Substance,
    base_url="https://gsrs.example.test/api/v1/substances",
    verify_ssl=False,
    auth=OAuth2AuthHandler(
        OAuth2Token(
            token_url="https://auth.example.test/oauth2/token",
            client_id="gsrs-clients",
            client_secret="secret",
            verify_ssl=False,
        )
    ),
)
```

When you pass your own `session` to a client or your own `opener` to
`OAuth2Token`, that object is responsible for its TLS configuration and
`verify_ssl` has no effect.

### Proxy support

`Http`, `Gsrs`, and `OAuth2Token` accept `proxy` and `no_proxy`. `proxy` is
either a proxy URL used for both HTTP and HTTPS, or a mapping of URL scheme to
proxy URL. A proxy URL without a scheme defaults to `http`:

```python
from gsrs.model import Substance
from gsrs.clients import Gsrs, OAuth2AuthHandler, OAuth2Token

client = Gsrs(
    resourceType=Substance,
    base_url="https://gsrs.example.test/api/v1/substances",
    proxy="http://proxy.example.test:3128",
    no_proxy="localhost,.internal.test",
    auth=OAuth2AuthHandler(
        OAuth2Token(
            token_url="https://auth.example.test/oauth2/token",
            client_id="gsrs-clients",
            client_secret="secret",
            proxy={"https": "http://proxy.example.test:3128"},
            no_proxy=["localhost", ".internal.test"],
        )
    ),
)
```

`no_proxy` accepts a comma separated string or a sequence of hosts. An entry
matches the host itself and its subdomains, so both `example.test` and
`.example.test` cover `api.example.test`; `*` bypasses the proxy for every host.

When `proxy` is not given, the standard proxy environment variables
(`http_proxy`, `https_proxy`, `no_proxy`, and their uppercase variants) are
used. Configure the proxy on `OAuth2Token` as well when the token endpoint must
also be reached through the proxy. As with `verify_ssl`, a caller supplied
`session` or `opener` is responsible for its own proxy configuration.

## Testing

```bash
python -m unittest discover -s tests -v
```

## License

MIT
