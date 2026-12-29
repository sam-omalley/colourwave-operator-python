"""
Tests for the Ingress the operator builds and the create-or-patch path that
strips retired annotations from existing Ingresses.

Run from the repo root with `make test`, or from this directory:
    pip install -r requirements.txt pytest
    pytest
"""
from unittest import mock

import pytest
from kubernetes import client

import main

BODY = {
    "apiVersion": "colourwave-python.lizardnode.com/v1alpha1",
    "kind": "ColourWave",
    "metadata": {"name": "demo1", "namespace": "colourwave", "uid": "uid-1"},
}

CORS_MIDDLEWARE = "traefik.ingress.kubernetes.io/router.middlewares"
CERTRESOLVER = "traefik.ingress.kubernetes.io/router.tls.certresolver"


def built_ingress():
    return main.build_ingress("demo1", "colourwave", BODY)


def test_built_ingress_enables_tls():
    annotations = built_ingress().metadata.annotations
    assert annotations["traefik.ingress.kubernetes.io/router.tls"] == "true"


def test_built_ingress_sets_no_retired_annotation():
    annotations = built_ingress().metadata.annotations
    assert CORS_MIDDLEWARE not in annotations
    assert CERTRESOLVER not in annotations
    for key in main.RETIRED_INGRESS_ANNOTATIONS:
        assert key not in annotations


def test_cors_middleware_and_certresolver_are_retired():
    assert CORS_MIDDLEWARE in main.RETIRED_INGRESS_ANNOTATIONS
    assert CERTRESOLVER in main.RETIRED_INGRESS_ANNOTATIONS


def test_built_ingress_routes_host_to_service():
    ingress = built_ingress()
    rule = ingress.spec.rules[0]
    assert rule.host == f"demo1.{main.DOMAIN}"
    backend = rule.http.paths[0].backend.service
    assert backend.name == "demo1"
    assert backend.port.number == 8080
    assert ingress.metadata.owner_references[0].uid == "uid-1"


def test_new_ingress_is_created_without_cleanup_patch():
    net_v1 = mock.Mock()
    ingress = built_ingress()

    main.create_or_patch_ingress(net_v1, "demo1", "colourwave", ingress)

    net_v1.create_namespaced_ingress.assert_called_once_with(namespace="colourwave", body=ingress)
    net_v1.patch_namespaced_ingress.assert_not_called()


def test_existing_ingress_has_retired_annotations_nulled():
    net_v1 = mock.Mock()
    net_v1.create_namespaced_ingress.side_effect = client.exceptions.ApiException(status=409)
    ingress = built_ingress()

    main.create_or_patch_ingress(net_v1, "demo1", "colourwave", ingress)

    assert net_v1.patch_namespaced_ingress.call_args_list == [
        mock.call(name="demo1", namespace="colourwave", body=ingress),
        mock.call(
            name="demo1",
            namespace="colourwave",
            body={"metadata": {"annotations": {CERTRESOLVER: None, CORS_MIDDLEWARE: None}}},
        ),
    ]


def test_other_create_errors_are_raised():
    net_v1 = mock.Mock()
    net_v1.create_namespaced_ingress.side_effect = client.exceptions.ApiException(status=500)

    with pytest.raises(client.exceptions.ApiException):
        main.create_or_patch_ingress(net_v1, "demo1", "colourwave", built_ingress())

    net_v1.patch_namespaced_ingress.assert_not_called()
