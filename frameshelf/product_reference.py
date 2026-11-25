"""Separate reusable team assets from photos scoped to a single project."""
from .people_reference import PeopleReferences

class TeamProductReferences(PeopleReferences):
    def __init__(self,store):
        super().__init__(store)
        self.setting='team_product_reference_v1'
        self.directory=store.root/'team-product-references'
        self.max_name=160
        self.kind='物品'

class ProjectReferences(PeopleReferences):
    def __init__(self,store):
        super().__init__(store)
        self.setting='project_reference_v1'
        self.directory=store.root/'project-references'
        self.max_name=32
        self.kind='素材参考'

    def for_project(self,name):
        return [item for item in self.load() if item['name']==name][:6]
