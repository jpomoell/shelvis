# This file is part of SHELVIS.
#
# Copyright 2024 SHELVIS developers
#
# Use of this source code is governed by a BSD-style license 
# that can be found in the LICENSE.md file.

"""Utilities for importing MAS/MAST data produced by Predictive Science Inc.
"""

import pathlib
import dataclasses

import numpy as np
import scipy.interpolate

import astropy.constants
import astropy.coordinates
import astropy.units as u

import pyhdf.SD as h4

from vtkmodules.vtkCommonDataModel import vtkStructuredGrid

from shelvis.io.dataset import DatasetBase
from shelvis.vtk.util import as_vtk_points
from shelvis.vtk.util import as_vtk_array


@dataclasses.dataclass
class MASVariable:
    """MAS/MAST container of data and coordinates of a variable
    """
    name : str
    data : astropy.units.Quantity
    lon : astropy.units.Quantity
    clt : astropy.units.Quantity
    r : astropy.units.Quantity

    @property
    def radius(self):
        return self.r

    @property
    def lat(self):
        return 0.5*np.pi*u.rad - self.clt


class MASUnits:
    """Class for attaching physical units to MAS/MAST normalized data
    """
    
    _bunit = 2.2068908*u.G
    _vunit = 481.3711*u.km/u.s
    _nunit = 1e8*u.cm**(-3)
    _tunit = 28.07067*u.MK
    _punit = 3.875717e-2*u.Pa
    _junit = 2.52325916e-07*u.A/u.m**2
    
    @staticmethod
    def magnetic_field():
        return MASUnits._bunit

    @staticmethod
    def velocity():
        return MASUnits._vunit

    @staticmethod
    def number_density():
        return MASUnits._nunit

    @staticmethod
    def mass_density():
        return MASUnits._nunit*astropy.constants.m_p

    @staticmethod
    def temperature():
        return MASUnits._tunit

    @staticmethod
    def pressure():
        return MASUnits._punit

    @staticmethod
    def current_density():
        return MASUnits._junit

    @staticmethod
    def length():
        return astropy.constants.R_sun

    @staticmethod
    def unit(name):
        if name in ("vr", "vt", "vp"):
            return MASUnits.velocity()
        if name in ("br", "bt", "bp"):
            return MASUnits.magnetic_field()
        if name in ("jr", "jt", "jp"):
            return MASUnits.current_density()
        if name in ("t"):
            return MASUnits.temperature()
        if name in ("p"):
            return MASUnits.pressure()
        if name in ("rho"):
            return MASUnits.mass_density()
        if name in ("n"):
            return MASUnits.number_density()
        

        raise ValueError(f"Undefined unit for variable '{name}'")


class MASData:

    @staticmethod
    def read(file_name, dtype=np.float64):
        """Read MAS/MAST hdf4 file

        Parameters
        ----------
        file_name : str
            Name of the .hdf file to read
        
        Returns
        -------
        data and coordinates converted to astropy.units.Quantity and MASCoordinates objects
        """
        
        file_path = pathlib.Path(file_name)

        if not file_path.is_file():
            raise FileNotFoundError(f"File '{file_path}' does not appear to exist.")
        
        # Read the file
        scidataset = h4.SD(str(file_path.resolve()))

        # If data does not contain at least 3 segments, skip
        if scidataset.info()[0] < 4:
            return

        # Infer name of the quantity from the file name
        variable_name = file_path.stem.split("002")[0]
                
        # Extract the dataset
        dataset = scidataset.select("Data-Set-2")

        # Get the data array and attach physical unit
        data = np.array(dataset.get(), dtype=dtype)*MASUnits.unit(variable_name)

        # Get the coordinates
        _lon, _clt, _r = [np.array(dataset.dim(d).getscale(), dtype=dtype) for d in range(data.ndim)]
        
        # Correct potential rounding issue
        _clt[ 0] = max(0.0, _clt[0])
        _clt[-1] = min(_clt[-1], np.pi)

        return MASVariable(name=variable_name, 
                           data=data, 
                           lon=_lon*u.rad, 
                           clt=_clt*u.rad, 
                           r=_r*MASUnits.length())
    
    @staticmethod
    def variable(varname, base_path):
        """Reads the data file associated with the given variable name
        """
        file_path = pathlib.Path(base_path) / "{}002.hdf".format(varname)
        
        return MASData.read(str(file_path))


class MASInterpolate:
    """Interpolation of MAST data

    NOTE: the interpolation employed here should be sufficient for most
    visualization uses. However, if accurate (e.g. flux-preserving) 
    interpolation is important, consider using another routine.
    
    Parameters
    ----------
    variable : MASVariable
        The variable to interpolate
    """
    
    def __init__(self, variable):
        
        # Create the interpolator
        self._interp \
            = scipy.interpolate.RegularGridInterpolator(self._crds(variable),
                                                        variable.data.value,
                                                        bounds_error=False,
                                                        fill_value=0.0)

        self.name = variable.name
        self.unit = variable.data.unit
        
    def _crds(self, variable):
        return variable.lon.value, variable.clt.value, variable.r.value

    def _wrap(self, lon):
        return (lon + 2.0*np.pi) % (2.0*np.pi)

    def to(self, variable):
        """Interpolate the member variable to the locations of `variable`

        Parameters
        ----------
        variable : MASVariable
            The variable that defines the grid locations to which self.variable 
            is interpolated

        Returns
        -------
        MASVariable containing the interpolated data 
        """

        # Get the source coordinates
        coordinates = self._crds(variable)

        # Number of grid points
        num_points = [len(c) for c in coordinates]

        # RegularGridInterpolator needs the coordinates as a list of (x,y,z) points,
        crds_grid = list(np.meshgrid(*coordinates, indexing='ij'))

        # Make sure longitude is in 0, 2pi range
        crds_grid[0] = self._wrap(crds_grid[0])

        # Reshape to point list
        crds_list = np.reshape(crds_grid, (3, -1), order='C').T

        # Interpolate
        interpolated_data = np.reshape(self._interp(crds_list), num_points)

        # Create the MASVariable
        masvar = MASVariable(self.name, 
                             interpolated_data*self.unit,
                             variable.lon,
                             variable.clt,
                             variable.r)
        
        return masvar
    

class Dataset(DatasetBase, vtkStructuredGrid):
    
    def __init__(self, coordinate_frame):
        
        DatasetBase.__init__(self, coordinate_frame=coordinate_frame)
        vtkStructuredGrid.__init__(self) 

    def _get_SkyCoords(self, variable, frame):

        _r, _lat, _lon = np.meshgrid(variable.radius.to_value(u.m),
                                    variable.lat.to_value(u.rad),
                                    variable.lon.to_value(u.rad), indexing="ij")
    
        coords \
            = astropy.coordinates.SkyCoord(radius=_r.flatten(order='F')*u.m,
                                        lat=_lat.flatten(order='F')*u.rad,
                                        lon=_lon.flatten(order='F')*u.rad,
                                        frame=frame)

        return coords
    
    def _get_cartesian_vector(self, vr, vt, vp):
    
        ph, th, r = np.meshgrid(vr.lon.to_value(u.rad), 
                                vr.clt.to_value(u.rad), 
                                vr.radius.si.value,
                                indexing="ij"
                                )

        _vr = vr.data.value
        _vt = vt.data.value
        _vp = vp.data.value

        vx = _vr*np.sin(th)*np.cos(ph) + _vt*np.cos(th)*np.cos(ph) - _vp*np.sin(ph)
        vy = _vr*np.sin(th)*np.sin(ph) + _vt*np.cos(th)*np.sin(ph) + _vp*np.cos(ph)
        vz = _vr*np.cos(th) - _vt*np.sin(th)

        return vx, vy, vz

    def get_transformed_vector(self, vr, vt, vp, frame):
        
        # Coordinates of the grid in the original system
        crds_old_frame = self._get_SkyCoords(vr, frame)

        # Coordinate of the grid in the transformed system
        crds_new_frame = crds_old_frame.transform_to(self.coordinate_frame)

        # Vec in cartesian basis in original frame
        vx, vy, vz = self._get_cartesian_vector(vr, vt, vp)

        # Field magnitude
        vabs = np.sqrt(vx*vx + vy*vy + vz*vz)

        # Unit vector components
        _vx = vx/vabs
        _vy = vy/vabs
        _vz = vz/vabs

        # Components of unit vector as SkyCoords
        _v = astropy.coordinates.SkyCoord(
                astropy.coordinates.CartesianRepresentation(_vx,
                                                            _vy,
                                                            _vz,
                                                             unit=u.m),
                frame=frame)

        # Transform
        _w = _v.transform_to(self.coordinate_frame)

        # Components in the new frame
        wx, wy, wz = vabs*_w.cartesian.get_xyz()

        return wx, wy, wz
        
    def from_variable(self, variable, frame):
        """Initialize the grid using a pysmsh field object instance

        Parameters
        ----------
        variable : MASVariable
            The field object that contains the mesh
        frame : astropy coordinate frame
            The coordinate frame that `field` is defined in
        """

        # Get coordinates of the mesh as SkyCoords
        coords = self._get_SkyCoords(variable, frame)        
        
        # Transform coordinates to the intended frame
        coords = coords.transform_to(self.coordinate_frame)

        # Coordinates are internally stored in SI and in the Cartesian basis
        x, y, z = coords.cartesian.get_xyz().si.value
       
        # Set dimensions
        self.dimensions = variable.data.shape[::-1]
        
        # Set grid coordinates
        self.points \
            = as_vtk_points(np.array((x, y, z)).T, deep_copy=True)
        
    def add_scalar(self, variable):
        """Add a scalar field to the dataset
        
        Note: A deep copy of the data is made so original data can be released
        """
        
        if (self.cells is None) or (self.points is None):
            raise ValueError("VTK object appears to be uninitialized.")

        # Input unit
        _unit = variable.data.unit
        
        # Convert to SI that is used internally by shelvis
        _array = variable.data.si.value
        
        if _array.size == self.cells.number_of_cells:
            _vtkdata = self.cell_data
        elif _array.size == self.points.number_of_points:
            _vtkdata = self.point_data
        else:
            raise ValueError("Array size not compatible as cell or point array.")
    
        # Add the array
        _vtkdata.AddArray(as_vtk_array(_array.flatten(),
                                       name=variable.name, 
                                       deep_copy=True))

        # Register the unit of the data
        self._unit_of[variable.name] = astropy.units.Unit(_unit.si/_unit.si.scale)

    def add_vector(self, components, name, frame):
        """Add a vector field to the dataset
        
        Note: A deep copy of the data is made so original data can be released
        """

        vx, vy, vz = self.get_transformed_vector(*components, frame)

        # Cartesian components of the vector field
        #vx, vy, vz = data

        if not (vx.size == vy.size == vz.size):
            raise ValueError("Vector components should all be of equal size.")

        # Input unit
        _unit = astropy.units.Unit(components[0].data.unit)
        
        # Convert to SI that is used internally by shelvis
        vx *= _unit.si.scale
        vy *= _unit.si.scale
        vz *= _unit.si.scale
    
        vector_field \
            = np.array([vx.flatten(),
                        vy.flatten(),
                        vz.flatten()]).T

        vtk_vector_field = as_vtk_array(vector_field, name, deep_copy=True)

        if vx.size == self.cells.number_of_cells:
            _vtkdata = self.cell_data
        elif vx.size == self.points.number_of_points:
            _vtkdata = self.point_data
        else:
            raise ValueError("Array size not compatible as cell or point array.")
    
        _vtkdata.AddArray(vtk_vector_field)

        # Register the unit of this variable
        self._unit_of[name] = astropy.units.Unit(_unit.si/_unit.si.scale)