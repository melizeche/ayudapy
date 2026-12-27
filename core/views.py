from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.core.serializers import serialize
from django.http import Http404
from django.shortcuts import (
    redirect,
    render,
    get_object_or_404,
)

from urllib.parse import quote_plus, urlencode
import json
import datetime
import base64

from .api import StatsSummaryView
from .forms import HelpRequestForm
from .models import Emergency, EmergencyContact, HelpRequest, HelpRequestOwner, FrequentAskedQuestion
from .serializers import HelpRequestGeoJSONSerializer
from .utils import text_to_image, image_to_base64
from org.models import DonationCenter


def home(request):
    context = {
        "emergencies": Emergency.objects.filter(active=True),
        "show_donation_centers": (
            settings.SHOW_DONATION_CENTERS and DonationCenter.objects.visible().exists()
        ),
    }
    return render(request, "home.html", context)


def set_owner_and_update_values(request, new_help_request):
    if 'user' in request.ayuda_session and request.ayuda_session['user'] is not None:
        user = request.ayuda_session['user']
        help_request_owner = HelpRequestOwner()
        help_request_owner.help_request = new_help_request
        help_request_owner.user_iid = user
        help_request_owner.save()

        # try to update user values
        if user.name is None:
            user.name = help_request_owner.help_request.name
            user.city = help_request_owner.help_request.city
            user.city_code = help_request_owner.help_request.city_code
            user.phone = help_request_owner.help_request.phone
            user.address = help_request_owner.help_request.address
            user.location = help_request_owner.help_request.location
            user.save()


def request_form(request):
    if request.method == "POST":
        form = HelpRequestForm(request.POST, request.FILES)
        if form.is_valid():
            new_help_request = form.save()
            try:
                set_owner_and_update_values(request, new_help_request)
            except Exception as e:
                # ignore if we can't set the help_request_ownser
                print(str(e))

            messages.success(request, "¡Se creó tu pedido exitosamente!")
            return redirect("pedidos-detail", id=new_help_request.id)
    else:
        form = HelpRequestForm()

    selected_categories = []
    if form.is_bound:
        for field in form.visible_fields():
            if field.name == 'categories':
                for category in field.subwidgets:
                    if category.data['selected']:
                        selected_categories.append(category.data['value'])
                break

    context = {"form": form, 'selected_categories': selected_categories}

    return render(request, "help_request/create.html", context)


def emergency_from_link(request):
    """The emergency page a visitor came from (``?emergencia=<slug>``), for the breadcrumb."""
    slug = request.GET.get("emergencia")
    if not slug:
        return None
    emergency = Emergency.objects.filter(slug=slug).first()
    if emergency is None or not (emergency.active or request.user.is_staff):
        return None
    return emergency


def view_request(request, id):
    help_request = get_object_or_404(HelpRequest, pk=id)
    active_requests = []
    if not help_request.active:
        active_requests = HelpRequest.objects.filter(phone=help_request.phone, active=True).order_by('-pk')
    vote_ctrl = {}
    vote_ctrl_cookie_key = 'votectrl'
    # cookie expiration
    dt = datetime.datetime(year=2067, month=12, day=31)

    context = {
        "help_request": help_request,
        "name": help_request.name,
        "thumbnail": help_request.thumb if help_request.picture else "/static/img/logo.jpg",
        "phone_number_img": image_to_base64(text_to_image(help_request.phone, 300, 50)),
        "whatsapp": '595'+help_request.phone[1:]+'?text=Hola+'+help_request.name
                    + ',+te+escribo+por+el+pedido+que+hiciste:+'+quote_plus(help_request.title)
                    + '+https:'+'/'+'/'+'ayudapy.org/pedidos/'+help_request.id.__str__(),
        "active_requests": active_requests,
        "emergency": emergency_from_link(request),
    }
    if request.POST:
        if request.POST['vote']:
            if vote_ctrl_cookie_key in request.COOKIES:
                try:
                    vote_ctrl = json.loads(base64.b64decode(request.COOKIES[vote_ctrl_cookie_key]))
                except:
                    pass

                try:
                    voteFlag = vote_ctrl["{id}".format(id=help_request.id)]
                except KeyError:
                    voteFlag = None

                if voteFlag is None:
                    if request.POST['vote'] == 'up':
                        help_request.upvotes += 1
                    elif request.POST['vote'] == 'down':
                        help_request.downvotes += 1
                    help_request.save()
                    vote_ctrl["{id}".format(id=help_request.id)] = True

    response = render(request, "help_request/details.html", context)

    if vote_ctrl_cookie_key not in request.COOKIES:
        # initialize control cookie
        if request.POST and request.POST['vote']:
            # set value in POST request if cookie not exists
            b = json.dumps({"{id}".format(id=help_request.id): True}).encode('utf-8')
        else:
            # set empty value in others requests
            b = json.dumps({}).encode('utf-8')
        value = base64.b64encode(b).decode('utf-8')
        response.set_cookie(vote_ctrl_cookie_key, value,
                            expires=dt)
    else:
        if request.POST:
            if request.POST['vote']:
                # update control cookie only in POST request
                b = json.dumps(vote_ctrl).encode('utf-8')
                value = base64.b64encode(b).decode('utf-8')
                response.set_cookie(vote_ctrl_cookie_key, value,
                                    expires=dt)
    return response


def view_faq(request):
    """ Frequent Asked Questions controller """
    try:
        faq_list = FrequentAskedQuestion.objects.filter(active=True)
    except:
        # no exception should break the flow.
        faq_list = []

    context = {
        'faq_list': faq_list
    }

    template = "footer/general_faq.html"

    return render(request, template, context)


def list_requests(request):
    open_requests = HelpRequest.objects.filter(active=True, resolved=False)
    cities = [(i['city'], i['city_code']) for i in open_requests.values(
        'city', 'city_code').distinct('city_code').order_by('city_code')]
    departments = (open_requests.exclude(department_code="")
                   .order_by("department_code", "department").distinct("department_code")
                   .values_list("department", "department_code"))
    context = {"list_cities": cities, "list_departments": departments}
    return render(request, "help_request/list.html", context)


def list_by_city(request, city):
    return _list_by_area(request, "city", city)


def list_by_department(request, department):
    return _list_by_area(request, "department", department)


def _list_by_area(request, area, code):
    filters = {f"{area}_code": code}
    list_help_requests = HelpRequest.objects.filter(active=True, resolved=False, **filters).order_by("-added", "-pk")
    first = list_help_requests.first()
    if first is None:
        raise Http404
    name = getattr(first, area)

    page = request.GET.get('page', 1)
    paginate_by = 25
    paginator = Paginator(list_help_requests, paginate_by)
    try:
        list_paginated = paginator.page(page)
    except PageNotAnInteger:
        list_paginated = paginator.page(1)
    except EmptyPage:
        list_paginated = paginator.page(paginator.num_pages)

    context = {"list_help": list_help_requests, area: name, "area": name,
               "map_query": urlencode(filters), "list_paginated": list_paginated}
    return render(request, "help_request/list_by_city.html", context)

def view_emergency(request, slug):
    """The page of one emergency: its help requests on a map and in a list, and phone numbers.

    Staff can preview an emergency before activating it.
    """
    emergency = get_object_or_404(Emergency, slug=slug)
    if not emergency.active and not request.user.is_staff:
        raise Http404

    help_requests = emergency.help_requests()
    paginator = Paginator(help_requests, 25)
    page = request.GET.get('page', 1)
    try:
        list_paginated = paginator.page(page)
    except PageNotAnInteger:
        list_paginated = paginator.page(1)
    except EmptyPage:
        list_paginated = paginator.page(paginator.num_pages)

    context = {
        "emergency": emergency,
        "list_paginated": list_paginated,
        "total": paginator.count,
        "geojson": HelpRequestGeoJSONSerializer(help_requests, many=True).data,
        "area": json.loads(emergency.area.geojson) if emergency.area else None,
        "general_contacts": EmergencyContact.objects.filter(emergency__isnull=True).order_by("order", "pk"),
        "contacts": emergency.contacts.all(),
    }
    return render(request, "help_request/emergency.html", context)


@login_required
def stats(request):
    datos = StatsSummaryView(request)
    context = {"datos": json.loads(datos.content)}
    return render(request, "stats/dashboard.html", context)
