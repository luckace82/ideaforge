"""Starting points for idea generation.

Asking a model for "ideas about agriculture" gives the same few every time.
Asking what goes wrong in one specific person's day, seen through one specific
lens, gives a wider spread (docs/DECISIONS.md, D5). Each batch uses one pairing.
"""
from __future__ import annotations

OPEN_CATEGORY = "Open-ended Exploration"

# category: (topic words for finding recent papers and discussions, people)
CATALOG: dict[str, tuple[str, list[str]]] = {
    "Artificial Intelligence and Machine Learning": ("language model agents", [
        "a data annotator paid per label", "an engineer on call for a recommendation model",
        "a small translation agency owner checking machine output", "a teacher trying to use AI on a slow laptop",
        "an auditor asked to sign off an AI system", "a hobbyist running models on one old GPU"]),
    "Software Engineering": ("software testing maintenance", [
        "a developer who inherited a ten-year-old codebase", "the only IT person at a 40-person company",
        "an open-source maintainer answering issues at night", "a QA tester at a company that releases weekly",
        "a freelancer juggling five clients' servers", "a new hire on day three trying to run the project"]),
    "Robotics and Automation": ("robot manipulation", [
        "a technician who services warehouse robots", "a small workshop owner with one CNC machine",
        "a school robotics club mentor", "a night-shift packer working beside a robot arm",
        "a farmer with a secondhand drone", "an integrator who programs the same cell for every client"]),
    "Cybersecurity": ("phishing vulnerability detection", [
        "a clinic receptionist who gets suspicious emails", "a lone security analyst drowning in alerts",
        "an accountant targeted by invoice fraud", "a parent managing the family's passwords",
        "a small web agency responsible for 60 old sites", "a volunteer running a charity's computers"]),
    "Healthcare and Biotechnology": ("patient monitoring", [
        "a nurse handing over at the end of a shift", "a daughter managing her father's six medicines",
        "a rural pharmacist", "a physiotherapist whose patients skip exercises",
        "a lab technician tracking samples by hand", "a dentist's receptionist facing no-shows"]),
    "Finance and Economics": ("household finance", [
        "a shopkeeper who sells on credit", "a bookkeeper closing the month for 20 small firms",
        "a migrant worker sending money home", "a treasurer of a savings group",
        "a freelancer with irregular income", "a landlord with four tenants and no system"]),
    "Education": ("learning feedback students", [
        "a teacher marking 120 essays over a weekend", "a student who fell behind in week two",
        "a parent who can't help with the homework", "a private tutor with 25 students",
        "a school exam coordinator", "an adult learning to read a second script"]),
    "Agriculture": ("crop livestock sensing", [
        "a potato farmer selling through a cooperative", "a cold-storage night supervisor",
        "a veterinary assistant driving between villages", "a beekeeper with hives at six sites",
        "a seed shop owner asked for advice all day", "the person who schedules a shared irrigation pump"]),
    "Energy and Environment": ("solar battery", [
        "a rooftop solar installer handling callbacks", "a tenant with an unexplained electricity bill",
        "a water-quality volunteer at a local river", "a building caretaker running an old boiler",
        "a waste collector planning a route", "a small factory's reluctant energy manager"]),
    "Science and Research": ("reproducibility data management", [
        "a PhD student rerunning someone else's analysis", "a field biologist with muddy notebooks",
        "a journal reviewer with one free evening", "a lab manager ordering supplies",
        "a citizen scientist logging sightings", "a librarian asked to archive research data"]),
    "Business and Entrepreneurship": ("small business operations", [
        "a caterer quoting for events", "a repair shop owner answering 'is it ready yet?'",
        "a wedding photographer chasing payments", "a trader selling to shops on trust",
        "a manager of 12 hourly staff", "someone closing down a business"]),
    "Consumer Technology": ("human computer interaction home", [
        "a grandparent with a new phone", "someone sharing a flat with three others",
        "a parent of a child with allergies", "a commuter with an unreliable bus",
        "someone moving to a new city", "a person clearing out a relative's house"]),
    OPEN_CATEGORY: ("", []),
}

GENERIC_PEOPLE = [
    "someone in their first month working in {c}", "the person who handles the paperwork in {c}",
    "a customer who gets let down by {c}", "someone with 30 years of experience in {c}",
    "a one-person business in {c}", "a volunteer helping out in {c}",
]

LENSES = [
    "a task still done on paper, in chat messages or in a spreadsheet",
    "a problem only discovered when it is already too late",
    "a cost or a wait that everybody accepts as normal",
    "information two people both need but only one of them has",
    "a mistake that keeps happening because nobody records it",
    "something only large organizations can afford today",
    "a moment when the person has to guess",
    "knowledge that disappears when one person leaves",
    "a tool that fails with no internet, little money or an old device",
    "proof or trust that is hard to establish between two sides",
]


def topic_for(category: str) -> str:
    return CATALOG.get(category, (category, []))[0] or category


def people_for(category: str) -> list[str]:
    if category == OPEN_CATEGORY:
        return [person for _, people in CATALOG.values() for person in people]
    people = CATALOG.get(category, ("", []))[1]
    return people or [p.format(c=category) for p in GENERIC_PEOPLE]
