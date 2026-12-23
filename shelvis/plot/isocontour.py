# This file is part of SHELVIS.
#
# Copyright 2024 SHELVIS developers
#
# Use of this source code is governed by a BSD-style license 
# that can be found in the LICENSE.md file.

"""Isocontour plot widget
"""

import numpy as np
import astropy.units
from traitlets import HasTraits

from shelvis import internal
import shelvis.widgets.contour
import shelvis.widgets.plot
from shelvis.renderers.plotly.polydata import PolyDataPlot


class IsocontourPlot(shelvis.widgets.plot.PlotWidget):
    """A widget for plotting an isocontour of a scalar.
    
    Extracts the surface defined by the coordinates at which 
    a scalar field attains a given set value.

    Parameters
    ----------
    data : 
        The object containing the mesh and data
    name: str
        Descriptive unique name for the plot
    variable: str
        The name of the scalar in `data` that defines the surface of constant value
    value: float
        The value of the constant that defines the isosurface
    unit : str or astropy.units.Unit, default: None
        The unit of `value`. If `None`, the same unit as in the data is used.            
    color: str, default: None
        Name of a scalar in `data` used to color the surface. If `None`, the same as `variable`. 
    color_unit : str or astropy.units.Unit, default: None
        The unit to use when painting using `color`.
    """

    def __init__(self, data, name, variable, value=None, unit=None, color=None, color_unit=None):

        super().__init__(name=name)

        # This plot requires a reference to the data
        self._data = data

        # Name of the variable in the dataset that is contoured
        self._contour_varname = variable

        # Name of the variable in the dataset that is used to paint the contour
        self._paint_varname = color if color is not None else variable

        # The unit in the isosurface slider
        _slider_unit = astropy.units.Unit(data.unit(variable)) if unit is None else astropy.units.Unit(unit)

        # The unit to use when coloring the surface 
        if color_unit is not None:
            self._paint_unit = astropy.units.Unit(color_unit)
        else:
            self._paint_unit = _slider_unit if color is None else data.unit(color)
        
        # The main unit of the plot is the paint unit
        self._unit = self._paint_unit

        # Create the contour value selection widget
        if value is None or np.isclose(value, 0.0):
            self._widget = shelvis.widgets.contour.Contour(value=0.0, unit=_slider_unit)
        else:
            self._widget = shelvis.widgets.contour.Contour(value=value, min=value/2.0, max=value*2.0, unit=_slider_unit)

        self._widget.contour.SetInputData(data)

    @property
    def contour(self):
        return self._widget

    @property
    def variable(self):
        """Returns the name of the variable used to define the isocontour
        """
        return self._contour_varname

    @property
    def color_unit(self):
        """Returns the unit of the variable used to color the isocontour
        """
        return self._paint_unit        

    @property
    def _scale(self):
        """Scaling constant from data length units to plot length units
        """
        return (internal.unit.length/self.unit_of_length).si.value

    def _set_menu_items(self):
        self._menu.children = [self._widget, self.cmap]
        self._menu.titles = ["Contour", "Colormap"]

    def _link_menu_items(self):

        HasTraits.observe(self._widget, self.update)
        self.update()
        
    def create_plot(self):

        # Ensure contouring variable is active
        self._data.GetPointData().SetActiveScalars(self._contour_varname)

        # Make sure widget is up to date
        self._widget.contour.Update()

        # Get the polydata of the contour surface
        poly_data = self._widget.contour.output

        # Ensure paint variable is active
        if self._paint_varname is not self.variable:
            self._data.GetPointData().SetActiveScalars(self._paint_varname)
        
        return PolyDataPlot.create_plot(poly_data,
                                        name=self._paint_varname,
                                        unit=self.unit,
                                        scale=self._scale)
    
    def update(self, change=None):

        self._data.GetPointData().SetActiveScalars(self.variable)
        self._widget.contour.Update()
        
        poly_data = self._widget.contour.output

        # Ensure paint variable is active
        if self._paint_varname is not self.variable:
            self._data.GetPointData().SetActiveScalars(self._paint_varname)

        with self._plot.parent.batch_update():
            PolyDataPlot.update(self._plot, 
                                poly_data, 
                                name=self._paint_varname,
                                unit=self.unit,
                                scale=self._scale)
      